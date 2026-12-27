# fact's stock image with the tools tare measures with, which its tests run (tests/conftest.py) and tare never
# downloads itself: scc, jscpd and the TypeScript plugin's Node.js tools. scc, jscpd, dependency-cruiser and typescript
# are at the versions of action.yml: change them together.
ARG FACT_STOCK_IMAGE
FROM ${FACT_STOCK_IMAGE}
USER root
ARG SCC_VERSION=4.1.0
RUN set -eu; \
    case "$(dpkg --print-architecture)" in \
        amd64) arch=x86_64; sha256=c7328436d3027f4357d3d7853f7dc3ac2bbcb4ca08f1adad91a27c593884079b ;; \
        arm64) arch=arm64; sha256=6e0d2a1f8d3540ba7df185477dec40bb7340f1b214bfd303147de5cad2bd7b8b ;; \
        *) echo "no scc release for this architecture" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /tmp/scc.tar.gz \
        "https://github.com/boyter/scc/releases/download/v${SCC_VERSION}/scc_Linux_${arch}.tar.gz"; \
    echo "${sha256}  /tmp/scc.tar.gz" | sha256sum -c -; \
    tar -xzf /tmp/scc.tar.gz -C /usr/local/bin scc; \
    rm /tmp/scc.tar.gz
RUN npm install --global \
        jscpd@5.4.3 \
        dependency-cruiser@18.9.1 \
        typescript@6.0.3 \
        eslint@10.17.0 \
        eslint-plugin-sonarjs@4.2.3 \
        @typescript-eslint/parser@8.77.0 \
        knip@6.58.0 \
        type-coverage@2.31.3 \
    && npm cache clean --force
USER fact
# The Python of action.yml. The stock image's 3.15 has no Linux arm64 wheel of complexipy 9.0.0 (uv.lock), which would
# then need Rust to build.
ENV UV_PYTHON=3.12
RUN uv python install 3.12
