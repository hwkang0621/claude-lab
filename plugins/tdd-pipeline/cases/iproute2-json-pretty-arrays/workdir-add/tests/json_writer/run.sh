#!/bin/sh
# Build and run the json_writer tests from the top of the source tree.
set -e
cd "$(dirname "$0")/../.."
mkdir -p build-tests
${CC:-gcc} -Wall -Iinclude -o build-tests/test_json_writer tests/json_writer/test_json_writer.c lib/json_writer.c
./build-tests/test_json_writer
