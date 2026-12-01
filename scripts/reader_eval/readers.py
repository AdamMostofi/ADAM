"""The four readers of the Stage 5.1 test (#38). Each reads one sentence at a time and returns facts as
{"subject", "predicate", "object"}; the harness adds the sentence's offsets. All run locally.

- rules:    grammar rules over spaCy's small English parser (en_core_web_sm).
- needle:   Cactus Needle as installed, offered one tool, record_fact.
- needle_trained: the same, with a LoRA adapter trained on half of the primer's approved facts.
- nuextract: NuExtract-1.5-tiny (0.5B, 4-bit GGUF) behind the local llama-server, filling a JSON template.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

from common import FACT_TOOL

HOME = Path.home()
NUEXTRACT = HOME / ".adam-data/models/nuextract/NuExtract-1.5-tiny.Q4_K_M.gguf"
LLAMA_SERVER = os.environ.get("ADAM_LLAMA_SERVER", str(HOME / ".local/bin/llama-server"))
ADAPTER = HOME / ".adam-data/models/needle3/reader-adapter.safetensors"


# ------------------------------------------------------------ rules
class RulesReader:
    name = "rules"

    def __init__(self):
        import spacy
        self.nlp = spacy.load("en_core_web_sm")

    @staticmethod
    def _phrase(tok) -> str:
        words = [t for t in tok.subtree if t.dep_ not in ("punct",) and t.lower_ not in ("the", "a", "an")]
        return " ".join(t.text for t in words).strip(" ,;:")

    PRONOUNS = {"i", "we", "you", "he", "she", "it", "they", "this", "that", "these", "those", "what", "which", "who",
                "one", "there"}

    def read(self, sentence: str) -> list[dict]:
        facts = self._read(sentence)
        # A fact about a bare pronoun ("they are disagreements") can't be used without resolving it: drop it.
        return [f for f in facts if f["subject"].lower() not in self.PRONOUNS]

    def _read(self, sentence: str) -> list[dict]:
        doc = self.nlp(sentence)
        out = []
        for tok in doc:
            subj = next((c for c in tok.children if c.dep_ in ("nsubj", "nsubjpass")), None)
            neg = any(c.dep_ == "neg" for c in tok.children)
            if tok.lemma_ == "be" and subj is not None:
                comp = next((c for c in tok.children if c.dep_ in ("attr", "acomp")), None)
                if comp is None:
                    continue
                s = self._phrase(subj)
                if comp.dep_ == "acomp":
                    pred = "not_is" if neg else "is"
                else:
                    every = any(t.lower_ in ("every", "all") for t in subj.subtree)
                    single = subj.pos_ == "PROPN" or s[:1] in "‘'\"“"
                    base = "instance_of" if single and not every else "subclass_of"
                    pred = ("not_" + base) if neg else base
                out.append({"subject": s, "predicate": pred, "object": self._phrase(comp)})
            elif tok.pos_ == "VERB" and subj is not None:
                s = self._phrase(subj)
                oprd = next((c for c in tok.children if c.dep_ == "oprd"), None)
                if tok.lemma_ in ("call", "name") and oprd is not None:
                    out.append({"subject": s, "predicate": "also_called", "object": self._phrase(oprd)})
                    continue
                dobj = next((c for c in tok.children if c.dep_ in ("dobj", "attr")), None)
                if tok.lemma_ == "define" and dobj is not None:
                    prep = next((c for c in tok.children if c.dep_ == "prep" and c.lower_ == "as"), None)
                    pobj = next((c for c in prep.children if c.dep_ == "pobj"), None) if prep is not None else None
                    if pobj is not None:
                        out.append({"subject": self._phrase(dobj), "predicate": "defined_as", "object": self._phrase(pobj)})
                        continue
                if dobj is not None:
                    pred = ("not_" if neg else "") + tok.lemma_
                    out.append({"subject": s, "predicate": pred, "object": self._phrase(dobj)})
                    continue
                prep = next((c for c in tok.children if c.dep_ == "prep"), None)
                pobj = next((c for c in prep.children if c.dep_ == "pobj"), None) if prep is not None else None
                if pobj is not None:
                    out.append({"subject": s, "predicate": f"{'not_' if neg else ''}{tok.lemma_}_{prep.lower_}",
                                "object": self._phrase(pobj)})
        return out

    def close(self):
        pass


# ------------------------------------------------------------ needle
class NeedleReader:
    name = "needle"

    def __init__(self, weights: str | None = None):
        from needle import Needle
        self.needle = Needle(tools=[FACT_TOOL], weights=weights) if weights else Needle(tools=[FACT_TOOL])

    def read(self, sentence: str) -> list[dict]:
        r = self.needle.complete(sentence)
        self.needle.reset()
        out = []
        for call in (r.get("function_calls") or []):
            a = call.get("arguments") or {}
            if call.get("name") == "record_fact" and a.get("subject") and a.get("object"):
                out.append({"subject": str(a["subject"]), "predicate": str(a.get("relation", "")), "object": str(a["object"])})
        return out

    def close(self):
        self.needle.close()


class TrainedNeedleReader(NeedleReader):
    name = "needle_trained"

    def __init__(self):
        if not ADAPTER.exists():
            raise FileNotFoundError(f"no trained adapter at {ADAPTER}")
        super().__init__(weights=str(ADAPTER))


# ------------------------------------------------------------ nuextract
TEMPLATE = json.dumps({"facts": [{"subject": "", "relation": "", "object": ""}]}, indent=4)


class NuExtractReader:
    name = "nuextract"

    def __init__(self, port: int = 8096):
        self.url = f"http://127.0.0.1:{port}"
        self.proc = subprocess.Popen([LLAMA_SERVER, "-m", str(NUEXTRACT), "-c", "2048", "--host", "127.0.0.1",
                                      "--port", str(port), "-t", "4"],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(120):
            time.sleep(0.5)
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=2) as r:
                    if r.status == 200:
                        return
            except Exception:  # noqa: BLE001
                pass
        raise RuntimeError("llama-server didn't start")

    def read(self, sentence: str) -> list[dict]:
        prompt = f"<|input|>\n### Template:\n{TEMPLATE}\n### Text:\n{sentence}\n\n<|output|>\n"
        body = json.dumps({"prompt": prompt, "max_tokens": 256, "temperature": 0, "stop": ["<|end-output|>", "<|input|>"]}).encode()
        req = urllib.request.Request(self.url + "/v1/completions", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            text = json.loads(r.read())["choices"][0]["text"]
        try:
            data = json.loads(text[text.find("{"): text.rfind("}") + 1])
        except Exception:  # noqa: BLE001
            return []
        out = []
        for f in data.get("facts", []) if isinstance(data, dict) else []:
            if isinstance(f, dict) and f.get("subject") and f.get("object"):
                out.append({"subject": str(f["subject"]), "predicate": str(f.get("relation", "")), "object": str(f["object"])})
        return out

    def server_peak_rss_mb(self) -> float | None:
        try:
            for line in Path(f"/proc/{self.proc.pid}/status").read_text().splitlines():
                if line.startswith("VmHWM:"):
                    return round(int(line.split()[1]) / 1024, 1)
        except OSError:
            return None
        return None

    def close(self):
        self.proc.terminate()
        self.proc.wait(timeout=10)


READERS = {"rules": RulesReader, "needle": NeedleReader, "needle_trained": TrainedNeedleReader, "nuextract": NuExtractReader}
