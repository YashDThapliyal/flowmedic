#!/usr/bin/env bash
# Fail loudly (and clearly) if the Docker daemon isn't reachable.
if ! docker info >/dev/null 2>&1; then
  echo "Docker is not running. Start Docker Desktop and retry." >&2
  exit 1
fi
