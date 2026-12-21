@echo off
setlocal
cd /d "%~dp0"
if not exist "llama.cpp\CMakeLists.txt" (
  echo Bundled llama.cpp source missing. Extract the complete ZIP again.
  exit /b 1
)
cmake -S llama.cpp -B llama.cpp/build -DGGML_CUDA=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF
if errorlevel 1 exit /b 1
cmake --build llama.cpp/build --config Release --target llama-server --parallel
if errorlevel 1 exit /b 1
