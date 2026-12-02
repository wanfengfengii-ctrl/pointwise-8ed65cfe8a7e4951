from http.server import ThreadingHTTPServer
from tempfile import TemporaryDirectory

from lamp.http import serve_lamp
from tests.support import LampRelay, Rehearsal, expect, running, scenario


class FaultRelay(LampRelay):
    def dispatch(self, method, path, query, body):
        window = None
        if method == "POST":
            with self.server.loss_lock:
                window = self.server.losses.pop(("lamp-post", path), None)
                if window is None:
                    window = self.server.losses.pop(("lamp-post", None), None)
        if window == "before":
            return None
        response = super().dispatch(method, path, query, body)
        return None if window == "after" else response


class AdoptionRehearsal(Rehearsal):
    def start(self):
        self.lamp_url = self.devices.enter_context(running(serve_lamp(self.lamp_database, 0)))
        relay = ThreadingHTTPServer(("127.0.0.1", 0), FaultRelay)
        relay.upstream = self.lamp_url
        relay.losses = self.losses
        relay.loss_lock = self.loss_lock
        self.relay_url = self.devices.enter_context(running(relay))
        self.open_desk()

    def lose_lamp_post(self, window, *, path=None):
        if window not in ("before", "after"):
            raise ValueError("window must be before or after")
        with self.loss_lock:
            self.losses[("lamp-post", path)] = window


def prepare(rig):
    rig.calibrate()
    rig.draft("warmup", {"L1": 60})
    rig.activate("S", "warmup")
    rig.adjust("A", 10)
    rig.adjust("B", 40)


def raw_level(state):
    return state["base"] + sum(state["active"].values())


def main():
    with TemporaryDirectory() as directory, AdoptionRehearsal(directory) as rig:
        prepare(rig)
        initial = rig.current()
        rig.draft("r2", {"L1": 60})
        draft_base = rig.preview("r2")["targets"][0]["expected_base"]
        rig.base("ordinary-base", 70)
        middle = rig.current()

        rig.lose_lamp_post("before")
        expect(rig.withdraw("ordinary-withdraw", "A", status=202)["status"], "pending")
        expect(rig.request("ordinary-withdraw", status=202)["status"], "pending")
        expect(rig.current(), middle)

        rig.lose_lamp_post("after")
        expect(rig.withdraw("ordinary-withdraw", "A", status=202)["status"], "pending")
        final = rig.current()
        rig.restart()
        expect(rig.current(), final)
        receipt = rig.request("ordinary-withdraw")["receipt"]
        actions = [
            [row["kind"], row["base"], row["brightness"]]
            for row in rig.history("S")["timeline"] if row["sequence"] > initial["sequence"]
        ]
        shown_after_b = rig.withdraw("ordinary-remove-b", "B")["receipt"]["brightness"]
        scenario(
            "adoption.v1", {"base": 60, "A": 10, "B": 40, "draft": "opening/r2"},
            {"raw_levels": [110, 120, 110], "shown": [100, 100, 100],
             "actions": [["base", 70, 100], ["withdraw", 70, 100]]},
            {"raw_levels": [raw_level(state) for state in (initial, middle, final)],
             "shown": [state["brightness"] for state in (initial, middle, final)], "actions": actions},
            {"early_preview": 60, "target": "A", "remaining": {"B": 40}, "after_b": 70},
            {"early_preview": draft_base, "target": receipt["parameters"]["adjustment_id"],
             "remaining": final["active"], "after_b": shown_after_b},
            ["scenes/records.py", "lamp/apply.py", "desk/outcomes.py", "review/timeline.py"],
            "Ordinary base and withdrawal commit separately. The ordinary draft is immediately visible.",
        )


if __name__ == "__main__":
    main()
