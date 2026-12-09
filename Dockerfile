FROM mambaorg/micromamba:1.5.10

WORKDIR /app
COPY --chown=$MAMBA_USER:$MAMBA_USER environment.yml /tmp/environment.yml
RUN micromamba create -y -n app -f /tmp/environment.yml && \
    micromamba clean --all --yes

COPY --chown=$MAMBA_USER:$MAMBA_USER app.py /app/app.py

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/opt/conda/envs/app/bin:$PATH \
    PORT=10000 \
    OMP_NUM_THREADS=1 \
    QUANTUM_XTB_TIMEOUT=240 \
    QUANTUM_XTB_MAX_ATOMS=100 \
    QUANTUM_XTB_MAX_CONCURRENT=1

EXPOSE 10000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "10000"]
