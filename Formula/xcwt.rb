class Xcwt < Formula
  desc "Prepare git worktrees of an iOS app, and build them with one shared cache"
  homepage "https://github.com/yyjim/xcwt"
  url "https://github.com/yyjim/xcwt/archive/refs/tags/0.2.1.tar.gz"
  sha256 "f7b634ffb2f18bfd622b7a630974cc6eb4abad19daa2ef2b6d0fc4c1f937e3ef"
  license "MIT"

  depends_on :macos
  depends_on "worktrunk"

  def install
    bin.install "bin/xcwt"
  end

  test do
    assert_equal "0.2.1", shell_output("#{bin}/xcwt --version").strip
  end
end
