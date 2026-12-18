FROM python:3.11.11-bookworm
ARG XAS_ODOO_REF=96359b03bae9dda0bb3732ed0e2a2d567142649f
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl libldap2-dev libsasl2-dev libpq-dev libxml2-dev libxslt1-dev \
    libjpeg-dev zlib1g-dev libffi-dev libssl-dev && rm -rf /var/lib/apt/lists/*
RUN mkdir /opt/odoo && curl -fsSL "https://github.com/odoo/odoo/archive/${XAS_ODOO_REF}.tar.gz" \
    | tar -xz --strip-components=1 -C /opt/odoo
RUN pip install --no-cache-dir -r /opt/odoo/requirements.txt
COPY . /src
ENV PYTHONPATH=/src/tools/as_shield/src:/opt/odoo PYTHONDONTWRITEBYTECODE=1
ENV XAS_ODOO_REF=${XAS_ODOO_REF}
WORKDIR /src
ENTRYPOINT ["python", "tools/as_shield/validation/run_linux.py"]
