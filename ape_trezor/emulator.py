import json
import shutil
import subprocess
import time
from pathlib import Path

from ape_trezor._emulator_relay import RELAY_PORT_OFFSET
from ape_trezor.exceptions import TrezorClientError

CONTAINER_NAME = "ape-trezor-emulator"
TREZOR_USER_ENV_IMAGE = "ghcr.io/trezor/trezor-user-env:latest"
CONTROLLER_PORT = 9001
EMULATOR_FIRMWARES = {"T2T1": "2-main", "T1B1": "1-main"}
DEFAULT_SEED = " ".join(["all"] * 12)
EMULATOR_READY_TIMEOUT_SECONDS = 60
CONTROLLER_RESPONSE_TIMEOUT_SECONDS = 180
EMULATOR_PORT = 21324
RELAY_SCRIPT = Path(__file__).parent / "_emulator_relay.py"


def run_command(*args: str) -> str:
    if not shutil.which(args[0]):
        raise TrezorClientError(f"`{args[0]}` is required to run the Trezor emulator.")

    result = subprocess.run(args, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise TrezorClientError(f"`{' '.join(args)}` failed:\n{result.stderr.strip()}")

    return result.stdout.strip()


def send_controller_commands(*commands: dict):
    from websockets.exceptions import WebSocketException
    from websockets.sync.client import connect

    deadline = time.monotonic() + EMULATOR_READY_TIMEOUT_SECONDS
    while True:
        try:
            websocket = connect(f"ws://127.0.0.1:{CONTROLLER_PORT}", open_timeout=5)
            break

        except (OSError, WebSocketException) as err:
            if time.monotonic() > deadline:
                raise TrezorClientError(
                    f"The Trezor emulator did not start, see `docker logs {CONTAINER_NAME}`."
                ) from err

            time.sleep(1)

    with websocket:
        websocket.recv()
        for command_id, command in enumerate(commands):
            websocket.send(json.dumps({**command, "id": command_id}))
            while True:
                response = json.loads(websocket.recv(timeout=CONTROLLER_RESPONSE_TIMEOUT_SECONDS))
                if response.get("id") == command_id:
                    break

            if not response.get("success"):
                raise TrezorClientError(f"Trezor emulator command failed: {response}")


def start_emulator(
    port: int, dashboard_port: int, model: str = "T2T1", seed: str = DEFAULT_SEED, pin: str = ""
):
    stop_emulator()
    run_command(
        "docker", "run", "-d", "--name", CONTAINER_NAME,
        "-p", f"{CONTROLLER_PORT}:9001", "-p", f"{dashboard_port}:9002",
        "-p", f"{port}:{EMULATOR_PORT + RELAY_PORT_OFFSET}/udp",
        "-p", f"{port + 1}:{EMULATOR_PORT + 1 + RELAY_PORT_OFFSET}/udp",
        TREZOR_USER_ENV_IMAGE,
    )  # fmt: skip
    send_controller_commands(
        {
            "type": "emulator-start",
            "model": model,
            "version": EMULATOR_FIRMWARES[model],
            "wipe": True,
        },
        {
            "type": "emulator-setup",
            "mnemonic": seed,
            "pin": pin,
            "passphrase_protection": False,
            "label": "ape",
            "needs_backup": False,
        },
    )
    run_command(
        "docker", "exec", "-d", CONTAINER_NAME, "python3", "-c", RELAY_SCRIPT.read_text()
    )  # fmt: skip


def stop_emulator():
    if run_command("docker", "ps", "-aq", "--filter", f"name=^{CONTAINER_NAME}$"):
        run_command("docker", "rm", "-f", CONTAINER_NAME)
