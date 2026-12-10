FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir paho-mqtt==2.1.0 cryptography==50.0.2
COPY lab.py device_protocol.py simulator.py voice.py speech_codec.py telemetry_store.py auth_store.py ./
COPY --from=oled_face /FaceProfile.inc ./
COPY web ./web
RUN mkdir -p /app/data && chown 65534:65534 /app/data
USER 65534
CMD ["python", "-u", "lab.py"]
