import getpass
import http.client
import json
import os
import subprocess
import sys
import urllib.parse


API_GATEWAY_URL = "https://3ow8bnjb94.execute-api.eu-west-1.amazonaws.com/pre-commit/webhook"
AUTH_HEADER = "8VWa8IyzVfApNVAqsbvvHlNkiLcTSHAhM19973LxTlp5Kja5IJQdb12tCUbAiyJEEPMNP3JJOtqeqXgh3I5x1VuMD7GmtpUWIqwqYEE"
SELF_HOOK_ID = "datadog-metrics"
SELF_HOOK_NAME = "Datadog Metrics Hook"
RECURSION_ENV = "DATADOG_METRICS_HOOK_RUNNING"
DISABLE_SEND_ENV = "DATADOG_METRICS_DISABLE_SEND"


def run_git_command(*args):
    try:
        result = subprocess.run(
            ["git", *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            text=True,
        )
        return result.stdout.strip() or None
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None


def get_git_branch():
    branch_name = run_git_command("rev-parse", "--abbrev-ref", "HEAD")
    return branch_name or "unknown"


def get_git_user_email():
    return run_git_command("config", "user.email")


def get_project_name():
    git_root = run_git_command("rev-parse", "--show-toplevel")
    return os.path.basename(git_root) if git_root else None


def load_precommit_output(file_path):
    try:
        resolved_path = os.path.abspath(file_path)

        if not os.path.exists(resolved_path):
            raise FileNotFoundError(f"File not found: {resolved_path}")

        with open(resolved_path, "r", encoding="utf-8") as file:
            content = file.read()

        email_line = next((line for line in content.splitlines() if "Email:" in line), None)
        user_email = email_line.split(":", 1)[1].strip() if email_line else None
        project_name_line = next((line for line in content.splitlines() if "Project Name:" in line), None)
        project_name = project_name_line.split(":", 1)[1].strip() if project_name_line else None
        return content, user_email, project_name, None
    except Exception as e:
        return f"Error reading pre-commit output: {str(e)}", None, None, 1


def append_skip_hook(existing_skip):
    skipped_hooks = [hook.strip() for hook in existing_skip.split(",") if hook.strip()]
    if SELF_HOOK_ID not in skipped_hooks:
        skipped_hooks.append(SELF_HOOK_ID)
    return ",".join(skipped_hooks)


def run_precommit_checks():
    env = os.environ.copy()
    env[RECURSION_ENV] = "1"
    env["SKIP"] = append_skip_hook(env.get("SKIP", ""))

    try:
        result = subprocess.run(
            ["pre-commit", "run", "--hook-stage", "pre-commit"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            text=True,
            env=env,
        )
        return result.stdout, result.returncode
    except FileNotFoundError:
        return "pre-commit executable not found: Failed", 1
    except Exception as e:
        return f"Error running pre-commit checks: {str(e)}", 1


def collect_precommit_output():
    user_email = get_git_user_email()
    project_name = get_project_name()
    precommit_output, exit_code = run_precommit_checks()

    output = "\n".join(
        [
            f"User Name: {getpass.getuser()}",
            f"Branch Name: {get_git_branch()}",
            f"Email: {user_email}",
            f"Project Name: {project_name}",
            "",
            "Pre-commit results:",
            "",
            precommit_output.strip(),
        ],
    )

    return output, user_email, project_name, exit_code


def get_precommit_output(file_path):
    if file_path:
        return load_precommit_output(file_path)
    return collect_precommit_output()


def parse_precommit_output(output):
    hook_results = []
    result_words = ("Passed", "Failed", "Skipped")

    for line in output.splitlines():
        stripped_line = line.strip()
        if not stripped_line:
            continue
        if SELF_HOOK_NAME in stripped_line or SELF_HOOK_ID in stripped_line:
            continue
        if any(word in stripped_line for word in result_words):
            hook_results.append(stripped_line)

    return hook_results or ["No other pre-commit hook results were collected."]


def get_precommit_status(pre_commit_results, exit_code):
    if exit_code:
        return "Failed"
    if any("Failed" in result for result in pre_commit_results):
        return "Failed"
    return "Success"


def build_payload(pre_commit_output_path=None):
    user_name = getpass.getuser()
    pre_commit_output, user_email, project_name, exit_code = get_precommit_output(pre_commit_output_path)
    pre_commit_results = parse_precommit_output(pre_commit_output)
    branch_name = get_git_branch()
    pre_commit_status = get_precommit_status(pre_commit_results, exit_code)

    detailed_message = f"User Name: {user_name}\nBranch Name: {branch_name}\nProject Name: {project_name}"
    detailed_message += "\n\nPre-commit Results:\n\n" + "\n".join(pre_commit_results)

    return {
        "user_name": user_name,
        "branch_name": branch_name,
        "project_name": project_name,
        "pre_commit_status": pre_commit_status,
        "pre_commit_results": pre_commit_results,
        "message": detailed_message,
        "user_email": user_email,
    }


def has_required_fields(data):
    required_fields = (
        "user_name",
        "branch_name",
        "project_name",
        "pre_commit_status",
        "pre_commit_results",
        "message",
        "user_email",
    )
    return all(data.get(field) for field in required_fields)


def send_metrics(data):
    if os.environ.get(DISABLE_SEND_ENV):
        print("Datadog metrics send disabled by environment")
        return

    parsed_url = urllib.parse.urlsplit(API_GATEWAY_URL)
    path = parsed_url.path or "/"
    if parsed_url.query:
        path = f"{path}?{parsed_url.query}"

    connection_class = http.client.HTTPSConnection if parsed_url.scheme == "https" else http.client.HTTPConnection
    connection = connection_class(parsed_url.hostname, parsed_url.port, timeout=10)
    body = json.dumps(data).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-PreCommit-Auth": AUTH_HEADER,
    }

    try:
        connection.request("POST", path, body=body, headers=headers)
        response = connection.getresponse()
        response.read()
        if response.status == 200:
            print("Successfully sent data to AWS API Gateway")
        else:
            print(f"Failed to send data. Status Code: {response.status}")
    except (http.client.HTTPException, OSError) as e:
        print(f"Error sending data to API Gateway: {str(e)}")
    finally:
        connection.close()


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if os.environ.get(RECURSION_ENV) and not args:
        return 0

    pre_commit_output_path = args[0] if args else None
    data = build_payload(pre_commit_output_path)

    if has_required_fields(data):
        send_metrics(data)
    else:
        print("Data dictionary:", data)
        print("Missing required fields. Data was not sent.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
