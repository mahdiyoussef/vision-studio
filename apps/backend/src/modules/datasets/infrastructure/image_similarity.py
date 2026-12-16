from PIL import Image


def difference_hash(image_path: str, hash_size: int = 8) -> str | None:
    try:
        with Image.open(image_path).convert("L").resize((hash_size + 1, hash_size), Image.BILINEAR) as img:
            px = img.load()
            w, h = img.size
            bits = []
            for y in range(h):
                for x in range(hash_size):
                    bits.append("1" if px[x, y] > px[x + 1, y] else "0")
            return hex(int("".join(bits), 2))[2:].zfill(16)
    except Exception:
        return None
