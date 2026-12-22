import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
from ape import accounts, networks
from trezorlib import models
from trezorlib.debuglink import DebugLink, LayoutContent
from trezorlib.models import TrezorModel
from trezorlib.transport import get_transport

from ape_trezor.client import EMULATOR_URL_ENV_VAR, get_emulator_path, open_session

HOME_SCREEN = "Homescreen"
ADDRESS_SCREEN_TITLE = "Signing address"
SCREEN_POLL_SECONDS = 0.3


@pytest.fixture(scope="session")
def debug_link():
    emulator_path = get_emulator_path(os.environ[EMULATOR_URL_ENV_VAR])
    debug_link = DebugLink(get_transport(emulator_path).find_debug())
    yield debug_link
    debug_link.close()


@pytest.fixture(scope="session")
def device_model() -> TrezorModel:
    return open_session().client.model


@pytest.fixture(autouse=True)
def mock_prompt_pin(mocker, debug_link):
    return mocker.patch(
        "ape_trezor.client.prompt_pin",
        side_effect=lambda _request: debug_link.encode_pin(debug_link.state().pin),
    )


@contextmanager
def answer_device_prompts(
    debug_link: DebugLink,
    device_model: TrezorModel,
    should_approve: Callable[[LayoutContent], bool],
) -> Iterator[None]:
    stop_event = threading.Event()
    # A Model One reports no screen contents. Every poll answers whatever prompt is up.
    screen_readable = device_model is not models.T1B1

    def answer_prompts():
        while not stop_event.is_set():
            layout = debug_link.read_layout(wait=False)
            if screen_readable and layout.main_component() == HOME_SCREEN:
                pass
            elif should_approve(layout):
                debug_link.press_yes()
            else:
                debug_link.press_no()

            time.sleep(SCREEN_POLL_SECONDS)

    answerer = threading.Thread(target=answer_prompts, daemon=True)
    answerer.start()
    yield
    stop_event.set()
    answerer.join()


@pytest.fixture
def approve_on_device(debug_link, device_model):
    with answer_device_prompts(debug_link, device_model, lambda _layout: True):
        yield


@pytest.fixture
def reject_on_device(debug_link, device_model):
    # The address screen has no cancel, its no button opens an "Address mismatch?" help dialog.
    with answer_device_prompts(
        debug_link, device_model, lambda layout: layout.title() == ADDRESS_SCREEN_TITLE
    ):
        yield


@pytest.fixture
def connection():
    with networks.ethereum.local.use_provider("test") as provider:
        yield provider


@pytest.fixture
def funded_account(connection):
    account = accounts.load("emulator-0")
    accounts.test_accounts[0].transfer(account, "1 ether")
    return account


@pytest.fixture
def trezor_account(funded_account, approve_on_device):
    return funded_account
