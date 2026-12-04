FROM gcr.io/oss-fuzz-base/base-builder-python:v1

COPY . $SRC/pdfreader
WORKDIR $SRC/pdfreader
COPY .clusterfuzzlite/build.sh $SRC/
