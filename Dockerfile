# The relay only (door.py). The desk itself runs on your own computer.
FROM python:3.13-alpine
COPY door.py /door.py
USER nobody
CMD ["python", "/door.py"]
