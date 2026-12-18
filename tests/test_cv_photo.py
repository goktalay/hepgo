"""CV'den fotoğraf adayı çıkarma: küçük (70 px) portreler alınır; simge ve gri siluet elenir. Sentetik görsellerle."""
import io
import random
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from app import cv_reader


def pdf_of(im):
    d = Path(tempfile.mkdtemp())
    im.save(d / 'cv.pdf')
    return d / 'cv.pdf'


def noise(w, h, seed=1):
    r = random.Random(seed)
    return Image.frombytes('RGB', (w, h), bytes(r.randrange(256) for _ in range(w * h * 3)))


def silhouette():
    im = Image.new('RGB', (100, 100), (205, 205, 205))
    d = ImageDraw.Draw(im)
    d.ellipse((35, 18, 65, 48), fill=(160, 160, 160))
    d.ellipse((20, 55, 80, 130), fill=(160, 160, 160))
    return im


def main():
    small = pdf_of(noise(70, 70))
    c = cv_reader.photo_candidates(small)
    assert len(c) == 1 and Image.open(io.BytesIO(c[0])).size == (70, 70), 'küçük portre alınmalı'
    assert cv_reader.sure_photo(small) and cv_reader.sure_photo(small, max_side=90)
    assert cv_reader.sure_photo(pdf_of(noise(120, 150, 2)), max_side=90) is None, 'büyük görsel model kararına kalır'
    assert len(cv_reader.photo_candidates(pdf_of(noise(54, 70, 3)))) == 1
    assert cv_reader.photo_candidates(pdf_of(noise(32, 32, 4))) == [], 'simge elenmeli'
    assert cv_reader.photo_candidates(pdf_of(noise(117, 39, 5))) == [], 'yatık logo elenmeli'
    assert cv_reader.is_placeholder(silhouette()) and not cv_reader.is_placeholder(noise(70, 70))
    assert cv_reader.photo_candidates(pdf_of(silhouette())) == [], 'gri siluet elenmeli'
    flat = Image.new('RGB', (80, 80), (255, 255, 255)); ImageDraw.Draw(flat).rectangle((10, 10, 70, 70), fill=(0, 60, 200))
    assert cv_reader.sure_photo(pdf_of(flat)) is None, 'az renkli logo modelsiz seçilmez'
    print('test_cv_photo: OK')


if __name__ == '__main__':
    main()
