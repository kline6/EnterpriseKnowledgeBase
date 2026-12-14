# Build all Kline inputs from this checkout in a single BuildKit solve.
# The named contexts override the image references in the standalone recipes.
group "default" {
  targets = ["kline"]
}

target "vector-model" {
  context    = "."
  dockerfile = "installer/Dockerfile-vector-model"
}

target "runtime-base" {
  context    = "."
  dockerfile = "installer/Dockerfile-base"
  args       = { VECTOR_MODEL_IMAGE = "kline-vector-input" }
  contexts   = { kline-vector-input = "target:vector-model" }
}

target "kline" {
  context    = "."
  dockerfile = "installer/Dockerfile"
  args       = { BASE_IMAGE = "kline-runtime-input" }
  contexts   = { kline-runtime-input = "target:runtime-base" }
  tags       = ["kline/kline:latest"]
}
