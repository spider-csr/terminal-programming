
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def main():

    interactive = "--interactive" in sys.argv

    arguments = [
        arg for arg in sys.argv[1:]
        if arg != "--interactive"
    ]

    if not arguments:
        print("No se indicó ningún archivo Java.")
        return

    source = Path(arguments[0]).resolve()

    if not source.is_file():
        print(f"No se encontró: {source}")
        return

    try:
        code = source.read_text(encoding="utf-8")

        match = re.search(
            r"^\s*package\s+([\w.]+)\s*;",
            code,
            re.MULTILINE
        )

        package = match.group(1) + "." if match else ""
        class_name = package + source.stem

        with tempfile.TemporaryDirectory() as temp:

            print(f"Archivo: {source.name}")
            print("\nCompilando Java...\n")

            result = subprocess.run(
                ["javac", "-d", temp, str(source)],
                cwd=source.parent,
                capture_output=True,
                text=True
            )

            if result.stdout:
                print(result.stdout)

            if result.stderr:
                print(result.stderr)

            if result.returncode != 0:
                print("\nLa compilación falló.")
                return

            print("Compilación correcta.")
            print("=" * 40)
            print("EJECUTANDO PROGRAMA")
            print("=" * 40)

            if interactive:
                execution = subprocess.run(
                    ["java", "-cp", temp, class_name],
                    cwd=source.parent,
                    timeout=60
                )

            else:
                execution = subprocess.run(
                    ["java", "-cp", temp, class_name],
                    cwd=source.parent,
                    capture_output=True,
                    text=True,
                    timeout=30
                )

                if execution.stdout:
                    print(execution.stdout, end="")

                if execution.stderr:
                    print(execution.stderr, end="")

            if execution.returncode == 0:
                print("\nPrograma finalizado correctamente.")
            else:
                print("\nEl programa terminó con errores.")

    except subprocess.TimeoutExpired:
        print("\nTiempo de ejecución agotado.")

    except Exception as error:
        print(f"\nError: {error}")


if __name__ == "__main__":
    main()

