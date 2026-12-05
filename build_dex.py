"""Compiles java/src into assets/sculpt.dex, or with --module ID a module's java/src into modules/ID/ID.dex.

java/stubs stand in for exteraGram's own classes at compile time only: they are left out of the DEX,
so on the phone the code links against the app's real MessageObject and TLRPC. A module's Java is compiled against
the player's classes too (left out of its DEX the same way): on the phone its loader's parent is the player's DEX.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
JDK = os.environ.get("SCULPT_JDK", r"C:\apktools\jdk21-extract\jdk-21.0.13+9")
SDK = os.environ.get("SCULPT_ANDROID_SDK", r"C:\apktools\android-sdk")
ANDROID_JAR = os.path.join(SDK, "platforms", "android-35", "android.jar")
D8_JAR = os.path.join(SDK, "build-tools", "35.0.0", "lib", "d8.jar")
MIN_API = "26"


def run(command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        sys.exit("%s\n%s%s" % (" ".join(command[:3]), result.stdout, result.stderr))


def main():
    module = sys.argv[sys.argv.index("--module") + 1] if "--module" in sys.argv else None
    work = tempfile.mkdtemp(prefix="sculpt_dex_")
    try:
        stubs = os.path.join(work, "stubs")
        player = os.path.join(work, "player")
        classes = os.path.join(work, "classes")
        out = os.path.join(work, "out")
        for folder in (stubs, player, classes, out):
            os.makedirs(folder)
        javac = os.path.join(JDK, "bin", "javac")
        java = os.path.join(JDK, "bin", "java")
        run([javac, "--release", "11", "-nowarn", "-cp", ANDROID_JAR, "-d", stubs]
            + glob.glob(os.path.join(HERE, "java", "stubs", "**", "*.java"), recursive=True))
        player_sources = glob.glob(os.path.join(HERE, "java", "src", "**", "*.java"), recursive=True)
        if module:
            run([javac, "--release", "11", "-Xlint:-options", "-nowarn", "-cp", os.pathsep.join([ANDROID_JAR, stubs]),
                 "-d", player] + player_sources)
            sources = glob.glob(os.path.join(HERE, "modules", module, "java", "src", "**", "*.java"), recursive=True)
            library = os.pathsep.join([ANDROID_JAR, stubs, player])
            target = os.path.join(HERE, "modules", module, module + ".dex")
        else:
            sources = player_sources
            library = os.pathsep.join([ANDROID_JAR, stubs])
            target = os.path.join(HERE, "assets", "sculpt.dex")
        run([javac, "--release", "11", "-Xlint:-options", "-cp", library, "-d", classes] + sources)
        compiled = glob.glob(os.path.join(classes, "**", "*.class"), recursive=True)
        d8 = [java, "-cp", D8_JAR, "com.android.tools.r8.D8", "--release", "--min-api", MIN_API,
              "--lib", ANDROID_JAR, "--classpath", stubs]
        if module:
            d8 += ["--classpath", player]
        run(d8 + ["--output", out] + compiled)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(os.path.join(out, "classes.dex"), target)
        print("built %s, %d bytes, %d classes" % (os.path.relpath(target, HERE), os.path.getsize(target), len(compiled)))
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
