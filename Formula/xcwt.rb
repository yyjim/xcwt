class Xcwt < Formula
  desc "Prepare git worktrees of an iOS app, and build them with one shared cache"
  homepage "https://github.com/yyjim/xcwt"
  url "https://github.com/yyjim/xcwt/archive/refs/tags/0.2.0.tar.gz"
  sha256 "0ff86a457a3f750235e78d91dfc240679e7879ad7772a8c4d919b67934a66c55"
  license "MIT"

  depends_on :macos
  depends_on "worktrunk"

  def install
    bin.install "bin/xcwt"
  end

  test do
    assert_equal "0.2.0", shell_output("#{bin}/xcwt --version").strip
  end
end
