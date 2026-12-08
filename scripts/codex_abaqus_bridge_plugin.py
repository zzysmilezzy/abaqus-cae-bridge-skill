"""Abaqus GUI menu for the local file bridge. Install in abaqus_plugins."""

from __future__ import print_function

import os
import sys

from abaqusGui import (
    AFXForm,
    FXMAPFUNC,
    SEL_TIMEOUT,
    getAFXApp,
    sendCommand,
    showAFXErrorDialog,
    showAFXInformationDialog,
)


DEFAULT_SCRIPTS = os.path.join(
    os.path.expanduser("~"), ".agents", "skills", "abaqus-cae-bridge", "scripts"
)
SCRIPTS = os.path.abspath(os.environ.get("CODEX_ABAQUS_BRIDGE_SCRIPTS", DEFAULT_SCRIPTS))


class BridgeMenu(AFXForm):
    ID_POLL = AFXForm.ID_LAST + 1

    def __init__(self, toolset, action):
        AFXForm.__init__(self, toolset)
        self.action = action
        self.owner = None
        self.runtime = None
        self.timer_pending = False
        self.last_error = ""
        FXMAPFUNC(self, SEL_TIMEOUT, self.ID_POLL, BridgeMenu.on_timeout)

    def getFirstDialog(self):
        try:
            self.action()
        except Exception as exc:
            showAFXErrorDialog(main_window, "Codex Bridge: %s" % exc)
        return None

    def _load_runtime(self):
        if self.runtime is None:
            if not os.path.isfile(os.path.join(SCRIPTS, "abaqus_cae_bridge.py")):
                raise RuntimeError("Bridge script missing from %s" % SCRIPTS)
            if SCRIPTS not in sys.path:
                sys.path.insert(0, SCRIPTS)
            import abaqus_cae_bridge
            self.runtime = abaqus_cae_bridge
        return self.runtime

    def _schedule(self):
        if not self.timer_pending:
            getAFXApp().addTimeout(200, self, self.ID_POLL)
            self.timer_pending = True

    def start(self):
        if self.owner is not None:
            self.status()
            return
        bridge = self._load_runtime()
        self.owner = bridge.start_bridge()
        self.last_error = ""
        try:
            self._schedule()
        except Exception:
            self._release()
            raise
        print("Codex Bridge listening: %s" % bridge.BRIDGE_DIR)
        print("Run abaqus_bridge_send.py --ping to verify the CAE connection.")

    def _release(self):
        self.owner.release()
        self.owner = None

    def stop(self):
        if self.owner is None:
            self.status()
            return
        self.runtime.bridge_stop()
        self._finish_stop()

    def _finish_stop(self):
        if not os.path.exists(self.runtime.ACTIVE):
            self._release()
            print("Codex Bridge stopped.")

    def status(self):
        bridge = self._load_runtime()
        if self.last_error:
            state = "Stopped after dispatch error: %s" % self.last_error
        elif self.owner is None:
            state = "Stopped in this window."
            if bridge.bridge_is_running(bridge.BRIDGE_DIR):
                state += " The folder is owned by another bridge."
        elif os.path.exists(bridge.STOP_FILE):
            state = "Stopping after the current command."
        elif os.path.exists(bridge.ACTIVE) or os.path.exists(bridge.INBOX):
            state = "A request is queued or running."
        else:
            state = "Listening. Use --ping to verify the connection from Codex."
        showAFXInformationDialog(main_window, "%s\n\nFolder: %s" % (state, bridge.BRIDGE_DIR))

    def on_timeout(self, sender, selector, data):
        self.timer_pending = False
        if self.owner is None:
            return 1

        bridge = self.runtime
        try:
            if os.path.exists(bridge.STOP_FILE):
                self._finish_stop()
            else:
                request = bridge.claim_request()
                if request is not None:
                    command = (
                        "import sys\n"
                        "_codex_scripts = %r\n"
                        "if _codex_scripts not in sys.path:\n"
                        "    sys.path.insert(0, _codex_scripts)\n"
                        "import abaqus_cae_bridge as _codex_bridge\n"
                        "_codex_bridge.execute_claimed_request(%r)\n"
                    ) % (SCRIPTS, request["id"])
                    sendCommand(command, False, False)
            if self.owner is not None:
                self._schedule()
        except Exception as exc:
            self.last_error = str(exc)
            self._release()
            print("Codex Bridge stopped after dispatch error: %s" % exc)
        return 1


main_window = getAFXApp().getAFXMainWindow()
toolset = main_window.getPluginToolset()
controller = BridgeMenu(toolset, lambda: controller.start())
for label, form in (
    ("Start", controller),
    ("Stop", BridgeMenu(toolset, controller.stop)),
    ("Status", BridgeMenu(toolset, controller.status)),
):
    toolset.registerGuiMenuButton(
        object=form,
        buttonText="Codex Bridge|" + label,
        version="1.0",
        description="Local file bridge for Abaqus/CAE",
    )
