"""Print the Homebrew formula for a source package: python3 packaging/formula.py dist/NAME-VERSION.tar.gz [URL]

The dependencies come as wheels with the checksums in uv.lock, which is inside the package. Building onnxruntime from source is not practical.
"""

import hashlib
import sys
from pathlib import Path

FORMULA = '''class AgentEvolutionFramework < Formula
  desc "Evidence-based reflection, memory and governance for coding agents"
  homepage "https://github.com/phaezer/agent-evolution-framework"
  url "{url}"
  sha256 "{sha256}"
  license "MIT"

  depends_on "uv" => :build
  depends_on "python@3.13"

  # Homebrew then leaves library ids that start with @rpath alone. See install.
  preserve_rpath

  def install
    ENV["UV_PROJECT_ENVIRONMENT"] = libexec
    ENV["UV_CACHE_DIR"] = buildpath/"uv-cache"
    system "uv", "sync", "--locked", "--no-dev", "--no-editable", "--link-mode", "copy",
           "--python", formula_opt_bin("python@3.13")/"python3.13", "--no-python-downloads"
    bin.install_symlink libexec/"bin/aef"
    return unless OS.mac?

    # The long ids Homebrew writes do not fit in the libraries inside some wheels.
    # Python loads these by path, so their id can be anything.
    libexec.glob("lib/**/*.{{dylib,so}}", File::FNM_DOTMATCH).each do |file|
      next if file.symlink?

      macho = MachO.open(file.to_s)
      id = macho.dylib_id if macho.dylib?
      next if id.nil? || id.start_with?("@rpath")

      MachO::Tools.change_dylib_id(file.to_s, "@rpath/#{{File.basename(id)}}")
      MachO.codesign!(file.to_s)
    end
  end

  def caveats
    <<~EOS
      AEF needs Docker, running. Start with:
        aef up
        aef key
    EOS
  end

  test do
    assert_match version.to_s, shell_output("#{{bin}}/aef --version")
    system libexec/"bin/python", "-c", "import cryptography.fernet, fastembed, onnxruntime, psycopg"
  end
end
'''

if __name__ == "__main__":
    package = Path(sys.argv[1])
    url = sys.argv[2] if len(sys.argv) > 2 else f"https://files.pythonhosted.org/packages/source/a/agent-evolution-framework/{package.name}"
    print(FORMULA.format(url=url, sha256=hashlib.sha256(package.read_bytes()).hexdigest()), end="")
