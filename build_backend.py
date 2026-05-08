import base64
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED
from zipfile import ZipFile


PACKAGE_NAME = "py-precommit-dd-logs"
NORMALIZED_NAME = "py_precommit_dd_logs"
VERSION = "0.1.0"
DIST_INFO = f"{NORMALIZED_NAME}-{VERSION}.dist-info"
SOURCE_DIR = Path(__file__).resolve().parent


def get_requires_for_build_wheel(config_settings=None):
    return []


def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None):
    dist_info_dir = Path(metadata_directory) / DIST_INFO
    dist_info_dir.mkdir(parents=True, exist_ok=True)

    for relative_path, content in metadata_files().items():
        path = Path(metadata_directory) / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    return DIST_INFO


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    wheel_name = f"{NORMALIZED_NAME}-{VERSION}-py3-none-any.whl"
    wheel_path = Path(wheel_directory) / wheel_name
    records = []

    with ZipFile(wheel_path, "w", ZIP_DEFLATED) as wheel:
        hook_source = (SOURCE_DIR / "datadog_metrics.py").read_bytes()
        add_to_wheel(wheel, "datadog_metrics.py", hook_source, records)

        for relative_path, content in metadata_files().items():
            add_to_wheel(wheel, relative_path, content.encode("utf-8"), records)

        record_path = f"{DIST_INFO}/RECORD"
        record_content = "".join(records) + f"{record_path},,\n"
        wheel.writestr(record_path, record_content)

    return wheel_name


def metadata_files():
    return {
        f"{DIST_INFO}/METADATA": "\n".join(
            [
                "Metadata-Version: 2.1",
                f"Name: {PACKAGE_NAME}",
                f"Version: {VERSION}",
                "Summary: Pre-commit hook for sending Datadog metrics",
                "",
            ],
        ),
        f"{DIST_INFO}/WHEEL": "\n".join(
            [
                "Wheel-Version: 1.0",
                "Generator: py-precommit-dd-logs",
                "Root-Is-Purelib: true",
                "Tag: py3-none-any",
                "",
            ],
        ),
        f"{DIST_INFO}/entry_points.txt": "\n".join(
            [
                "[console_scripts]",
                "datadog-metrics = datadog_metrics:main",
                "",
            ],
        ),
    }


def add_to_wheel(wheel, relative_path, content, records):
    wheel.writestr(relative_path, content)
    records.append(record_line(relative_path, content))


def record_line(relative_path, content):
    digest = hashlib.sha256(content).digest()
    encoded_digest = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    size = len(content)
    return f"{relative_path},sha256={encoded_digest},{size}\n"
