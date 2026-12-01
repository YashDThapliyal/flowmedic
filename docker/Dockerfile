# EDA toolchain for FlowMedic: Verilator (lint), Icarus Verilog (sim), Yosys (synth).
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends verilator iverilog yosys make \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /work
CMD ["sleep", "infinity"]
