# AWS Transform CLI in a container: it sees only the folder being checked and the credentials passed for one run.
FROM public.ecr.aws/docker/library/node:22-bookworm
RUN apt-get update -qq && apt-get install -y -qq git python3 jq iproute2 >/dev/null && rm -rf /var/lib/apt/lists/*
RUN useradd -m runner && install -d -o runner /work
USER runner
RUN curl -fsSL https://transform-cli.awsstatic.com/install.sh -o /tmp/install.sh && bash /tmp/install.sh
ENV PATH=/home/runner/.local/bin:/home/runner/bin:$PATH AWS_EC2_METADATA_DISABLED=true
WORKDIR /work
