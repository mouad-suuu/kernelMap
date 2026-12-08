#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LINUX_DIR="${ROOT_DIR}/repos/linux"
JOBS="$(nproc)"

mkdir -p "${ROOT_DIR}/repos"

if [ ! -d "${LINUX_DIR}/.git" ]; then
  echo "[setup_linux] Shallow cloning torvalds/linux into ${LINUX_DIR}..."
  git clone --depth 1 https://github.com/torvalds/linux.git "${LINUX_DIR}"
else
  echo "[setup_linux] Using existing Linux tree at ${LINUX_DIR}"
fi

missing_tools=()
for tool in flex bison bc perl clang; do
  if ! command -v "${tool}" >/dev/null 2>&1; then
    missing_tools+=("${tool}")
  fi
done

if [ ${#missing_tools[@]} -gt 0 ]; then
  echo "[setup_linux] Missing required Kbuild tool(s): ${missing_tools[*]}"
  if sudo -n true 2>/dev/null; then
    echo "[setup_linux] Installing missing packages via apt-get..."
    sudo apt-get update && sudo apt-get install -y "${missing_tools[@]}"
  else
    echo "[setup_linux] ERROR: Cannot run sudo non-interactively."
    echo "[setup_linux] Please install the missing packages manually:"
    echo "    sudo apt-get update && sudo apt-get install -y ${missing_tools[*]}"
    exit 2
  fi
fi

echo "[setup_linux] Configuring Linux kernel (defconfig + DWARF debug info, no objtool)..."
make -C "${LINUX_DIR}" CC=clang defconfig

"${LINUX_DIR}/scripts/config" --file "${LINUX_DIR}/.config" \
  --disable CONFIG_STACK_VALIDATION \
  --disable CONFIG_UNWINDER_ORC \
  --disable CONFIG_CPU_MITIGATIONS \
  --disable CONFIG_MITIGATION_RETPOLINE \
  --disable CONFIG_MITIGATION_RETHUNK \
  --disable CONFIG_X86_KERNEL_IBT \
  --disable CONFIG_DEBUG_ENTRY \
  --disable CONFIG_NOINSTR_VALIDATION \
  --disable CONFIG_OBJTOOL \
  --enable CONFIG_UNWINDER_FRAME_POINTER \
  --enable CONFIG_DEBUG_INFO \
  --enable CONFIG_DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT \
  --disable CONFIG_DEBUG_INFO_NONE

make -C "${LINUX_DIR}" CC=clang olddefconfig
make -C "${LINUX_DIR}" CC=clang -j"${JOBS}" prepare

echo "[setup_linux] Building scoped core subsystems (mm/ and core VFS fs/*.o, excluding drivers/)..."
make -C "${LINUX_DIR}" CC=clang -j"${JOBS}" mm/
make -C "${LINUX_DIR}" CC=clang -j"${JOBS}" \
  fs/open.o fs/read_write.o fs/file_table.o fs/super.o \
  fs/namei.o fs/namespace.o fs/dcache.o fs/inode.o \
  fs/file.o fs/attr.o fs/stat.o fs/libfs.o

echo "[setup_linux] Generating compile_commands.json..."
python3 "${LINUX_DIR}/scripts/clang-tools/gen_compile_commands.py" \
  -d "${LINUX_DIR}" \
  -o "${LINUX_DIR}/compile_commands.json"

echo "[setup_linux] Done: ${LINUX_DIR}/compile_commands.json"
