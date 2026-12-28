class Xcwt < Formula
  desc "Prepare git worktrees of an iOS app, and build them with one shared cache"
  homepage "https://github.com/yyjim/xcwt"
  url "https://github.com/yyjim/xcwt/archive/refs/tags/0.2.2.tar.gz"
  sha256 "2f1d6212a4a4674822e31e06994a57d565d13f1f9a37a63bd45f30306fc90631"
  license "MIT"

  depends_on :macos
  depends_on "worktrunk"

  def install
    bin.install "bin/xcwt"
  end

  test do
    assert_equal "0.2.2", shell_output("#{bin}/xcwt --version").strip
  end
end
