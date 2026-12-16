"""Build and serve the prince.25wear shop with the Python standard library."""
import argparse
import json
import re
from html import escape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import settings

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"


def whatsapp_url(value):
    """Return an explicit empty URL in preview mode. Reject invalid numbers."""
    number = re.sub(r"[\s()-]", "", str(value)).removeprefix("+")
    if not number:
        return ""
    if re.fullmatch(r"0[567][0-9]{8}", number):
        number = "213" + number[1:]
    if not re.fullmatch(r"[1-9][0-9]{7,14}", number):
        raise ValueError("Check WHATSAPP_NUMBER in settings.py. Use international digits only.")
    if number.startswith("213") and not re.fullmatch(r"213[0-9]{9}", number):
        raise ValueError("Use 213 followed by nine digits without the local 0.")
    return "https://wa.me/" + number


def product_image(item):
    """Prefer an owner's photo over the replaceable vector illustration."""
    assets = DIST / "assets"
    for ext in ("png", "webp", "jpg", "jpeg", "avif"):
        path = f'photos/{item["id"]}.{ext}'
        if (assets / path).is_file():
            return path
    base = bytes.fromhex(item["swatch"][1:])
    def shade(fraction):
        target = 0 if fraction < 0 else 255
        return "#" + bytes(round(x + (target - x) * abs(fraction)) for x in base).hex()
    template = (ROOT / "hoodie.svg").read_text(encoding="utf-8")
    for name, weight in {"light": 0.17, "mid": 0.05, "base": 0, "low": -0.27,
                         "dark": -0.50, "deep": -0.78}.items():
        template = template.replace("@" + name, shade(weight))
    logo = "#183528" if sum(base) > 500 else "#f6ecd7"
    svg = template.replace("@print", logo).replace("@brand", escape(settings.BRAND))
    filename = f'placeholder-{item["id"]}.svg'
    (assets / filename).write_text(svg, encoding="utf-8")
    return filename


def configuration():
    if type(settings.PRICE_DA) is not int or settings.PRICE_DA < 1:
        raise ValueError("Set PRICE_DA to a positive whole number.")
    colors = [c.copy() for c in settings.COLORS]
    if not colors or len({c["id"] for c in colors}) != len(colors):
        raise ValueError("Each hoodie needs a unique id.")
    if not settings.SIZES or not all(re.fullmatch("[A-Z0-9-]+", s) for s in settings.SIZES):
        raise ValueError("Provide sizes like S, M, L, XL.")
    for item in colors:
        for field in ("swatch", "ink"):
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", item[field]):
                raise ValueError("Use six-digit hex colors.")
        if not re.fullmatch("[a-zA-Z0-9_-]+", item["id"]):
            raise ValueError("Invalid product id.")
        item["image"] = product_image(item)
    return dict(brand=settings.BRAND, product=settings.PRODUCT, price=settings.PRICE_DA,
                colors=colors, sizes=settings.SIZES, whatsapp=whatsapp_url(settings.WHATSAPP_NUMBER))


def render(config):
    """Generate product markup and configuration from the same catalog."""
    page = (ROOT / "shop.html").read_text(encoding="utf-8")
    cards, swatches = [], []
    price = f'{config["price"]:,}'.replace(",", "\u202f") + " DA"
    product = escape(config["product"]["fr"])
    for index, color in enumerate(config["colors"]):
        name = escape(color["fr"])
        image = "assets/" + color["image"]
        swatches.append(f'''<button class="tone" data-tone="{index}" aria-pressed="{str(index == 0).lower()}"
            aria-label="{name}" title="{name}" style="--tone:{color['swatch']}"></button>''')
        cards.append(f'''<button class="card" data-order="{index}" style="--n:{index}">
          <span class="studio"><img src="{image}" loading="lazy" width="600" height="600" alt="">
            <span class="plus"><svg class="icon" aria-hidden="true"><use href="#plus"/></svg></span></span>
          <span class="caption"><strong data-product>{product}</strong>
          <span data-price dir="ltr">{price}</span></span>
          <span class="colour"><i style="--tone:{color['swatch']}"></i><span data-color="{index}">{name}</span></span>
        </button>''')
    first = config["colors"][0]
    values = {
        "BRAND": escape(config["brand"]), "PRICE": price, "PRODUCT": product,
        "PHOTO": first["image"], "COLOR": escape(first["fr"]), "INK": first["ink"],
        "SWATCHES": "\n".join(swatches), "CARDS": "\n".join(cards),
        "SIZES": "".join(f'<button type="button" class="size" data-size="{s}" aria-pressed="false">{s}</button>' for s in config["sizes"]),
        "CONFIG": json.dumps(config, ensure_ascii=False).replace("<", r"\u003c"),
    }
    return re.sub(r"@@([A-Z]+)@@", lambda match: values[match[1]], page)


def build():
    config = configuration()
    (DIST / "index.html").write_text(render(config), encoding="utf-8")
    print("WhatsApp orders enabled." if config["whatsapp"] else
          "Preview mode. Set WHATSAPP_NUMBER in settings.py to enable WhatsApp orders.")


class ShopHandler(SimpleHTTPRequestHandler):
    """Only expose storefront files. No form data is posted to this server."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def send_head(self):
        path = urlsplit(self.path).path
        if path not in ("/", "/index.html", "/shop.css", "/shop.js", "/order.js") and not re.fullmatch(
                r"/assets/(?:photos/)?[a-zA-Z0-9_-]+\.[a-zA-Z0-9]+", path):
            return self.send_error(404)
        return super().send_head()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="Export dist/ and exit")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    build()
    if not args.build:
        with ThreadingHTTPServer(("127.0.0.1", args.port), ShopHandler) as server:
            print(f"Open http://127.0.0.1:{server.server_port}/   (Ctrl+C to stop)")
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
