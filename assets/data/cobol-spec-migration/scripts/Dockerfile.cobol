FROM debian@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends gnucobol3=3.2-3 gcc libc6-dev >/dev/null && rm -rf /var/lib/apt/lists/*
