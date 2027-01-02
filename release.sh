#!/bin/bash
# Usage: release.sh. Packs the last commit into build.noindex/release: the archive, and on a Mac its Homebrew formula
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
export PATH="$HOME/.blood/bin:$PATH" COPYFILE_DISABLE=1
out="$here/build.noindex/release"
rm -rf "$out"
mkdir -p "$out/source"
git -C "$here" archive HEAD | tar -x -C "$out/source"
version=$("$out/source/run.sh" version)
grep -q "version: \"$version\"" "$out/source/app/package.blood" || { echo "assets/Info.plist and app/package.blood have different versions" >&2; exit 1; }
name="breview-$version"
mkdir "$out/$name"
if [ "$(uname)" = Darwin ]; then contents="$out/$name/BReview.app/Contents"; else contents="$out/$name"; fi
"$out/source/build.sh" "$contents"
rm -rf "$out/source/service/tests"
cp -R "$out/source/"{service,assets,run.sh,install.sh,uninstall.sh,LICENSE} "$out/$name/"
cp "$HOME/.blood/toolchains/v$(sed -n 's/.*toolchain: "\(.*\)".*/\1/p' "$out/source/app/package.blood")/THIRD-PARTY-NOTICES.md" "$out/$name/"
if grep -rqa "$HOME" "$out/$name"; then echo "The archive would contain the path of your home folder" >&2; exit 1; fi
if [ "$(uname)" != Darwin ]; then
  mkdir "$out/$name/lib"
  cp /usr/local/lib/libwgpu_native.so "$out/$name/lib/"
  echo "linux-$(uname -m)" > "$out/$name/package"
  tar --owner=0 --group=0 -czf "$out/$name-linux-$(uname -m).tar.gz" -C "$out" "$name"
  rm -rf "$out/source"
  echo "Packed $name in $out"
  exit
fi
tar --no-xattrs --uid 0 --gid 0 --uname root --gname wheel -czf "$out/$name-arm64.tar.gz" -C "$out" "$name"
sum=$(shasum -a 256 "$out/$name-arm64.tar.gz" | cut -d' ' -f1)
cat > "$out/breview.rb" <<FORMULA
class Breview < Formula
  desc "Review pull requests next to your own coding agent"
  homepage "https://github.com/raheelriax/breview"
  url "https://github.com/raheelriax/breview/releases/download/v$version/$name-arm64.tar.gz"
  sha256 "$sum"
  license "MIT"

  depends_on arch: :arm64
  depends_on "gh"
  depends_on macos: :sequoia
  depends_on "python@3.14"

  def install
    libexec.install Dir["*"]
    bin.install_symlink libexec/"run.sh" => "breview"
  end

  def caveats
    <<~TEXT
      To open BReview from Spotlight, run once:
        breview install
    TEXT
  end

  test do
    assert_equal version.to_s, shell_output("#{bin}/breview version").strip
  end
end
FORMULA
rm -rf "$out/source"
echo "Packed $name in $out"
