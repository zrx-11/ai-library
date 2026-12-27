from PIL import Image, ImageDraw, ImageFont
import os
out = os.path.dirname(os.path.abspath(__file__))
os.makedirs(out, exist_ok=True)
S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([40, 40, S-40, S-40], radius=210, fill=(18, 62, 58, 255))
d.rounded_rectangle([100, 100, S-100, S-100], radius=170, outline=(214, 178, 104, 255), width=22)
font = None
for fp in [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\msyh.ttc"]:
    if os.path.exists(fp):
        try:
            font = ImageFont.truetype(fp, 540); break
        except Exception:
            pass
if font is None:
    font = ImageFont.load_default()
text = "枢"
bbox = d.textbbox((0,0), text, font=font)
w, h = bbox[2]-bbox[0], bbox[3]-bbox[1]
d.text(((S-w)/2 - bbox[0], (S-h)/2 - bbox[1] - 10), text, font=font, fill=(245, 226, 176, 255))
img.save(os.path.join(out, "zhishu_icon.png"))
img.save(os.path.join(out, "zhishu.ico"), sizes=[(256,256),(128,128),(64,64),(48,48),(32,32),(16,16)])
print("ICON_OK")
