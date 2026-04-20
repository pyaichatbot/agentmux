"""XML message protocol for agent-to-agent communication."""
from __future__ import annotations
import uuid
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List

from .config import VALID_KINDS


@dataclass
class Message:
    kind: str                       # task | ack | result | error | ping | note | memory
    sender: str
    recipient: str
    body: str = ""
    msg_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    ref_id: Optional[str] = None    # for replies: links back to original task
    task_id: Optional[str] = None   # DAG task node id
    graph_id: Optional[str] = None  # DAG graph id
    ts: float = field(default_factory=time.time)
    deadline: Optional[float] = None
    meta: Dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if self.kind not in VALID_KINDS:
            raise ValueError(f"invalid kind: {self.kind}")
        if not self.sender or not self.recipient:
            raise ValueError("sender and recipient required")
        if self.kind in {"ack", "result", "error"} and not self.ref_id:
            raise ValueError(f"{self.kind} requires ref_id")

    def to_xml(self) -> str:
        attrib = {
            "id": self.msg_id,
            "kind": self.kind,
            "from": self.sender,
            "to": self.recipient,
            "ts": f"{self.ts:.3f}",
        }
        if self.ref_id:
            attrib["ref"] = self.ref_id
        if self.task_id:
            attrib["task"] = self.task_id
        if self.graph_id:
            attrib["graph"] = self.graph_id
        if self.deadline:
            attrib["deadline"] = f"{self.deadline:.3f}"
        root = ET.Element("agentmux", attrib=attrib)
        body = ET.SubElement(root, "body")
        body.text = self.body
        if self.meta:
            meta = ET.SubElement(root, "meta")
            for k, v in self.meta.items():
                item = ET.SubElement(meta, "item", attrib={"key": k})
                item.text = str(v)
        return ET.tostring(root, encoding="unicode")

    @classmethod
    def from_xml(cls, xml_str: str) -> "Message":
        root = ET.fromstring(xml_str)
        body_el = root.find("body")
        meta_el = root.find("meta")
        meta: Dict[str, Any] = {}
        if meta_el is not None:
            for item in meta_el.findall("item"):
                meta[item.attrib["key"]] = item.text or ""
        return cls(
            msg_id=root.attrib["id"],
            kind=root.attrib["kind"],
            sender=root.attrib["from"],
            recipient=root.attrib["to"],
            ts=float(root.attrib.get("ts", time.time())),
            ref_id=root.attrib.get("ref"),
            task_id=root.attrib.get("task"),
            graph_id=root.attrib.get("graph"),
            deadline=float(root.attrib["deadline"]) if "deadline" in root.attrib else None,
            body=(body_el.text or "") if body_el is not None else "",
            meta=meta,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.msg_id, "kind": self.kind, "from": self.sender,
            "to": self.recipient, "ref": self.ref_id, "task": self.task_id,
            "graph": self.graph_id, "body": self.body, "ts": self.ts,
            "deadline": self.deadline, "meta": self.meta,
        }

    def ack(self, body: str = "ok") -> "Message":
        return Message(
            kind="ack", sender=self.recipient, recipient=self.sender,
            body=body, ref_id=self.msg_id, task_id=self.task_id, graph_id=self.graph_id,
        )

    def result(self, body: str, meta: Optional[Dict[str, Any]] = None) -> "Message":
        return Message(
            kind="result", sender=self.recipient, recipient=self.sender,
            body=body, ref_id=self.msg_id, task_id=self.task_id, graph_id=self.graph_id,
            meta=meta or {},
        )

    def error(self, body: str) -> "Message":
        return Message(
            kind="error", sender=self.recipient, recipient=self.sender,
            body=body, ref_id=self.msg_id, task_id=self.task_id, graph_id=self.graph_id,
        )


MARKER_START = "<<<AGENTMUX"
MARKER_END = "AGENTMUX>>>"


def wrap(msg: Message) -> str:
    """Wrap message with markers so agents can extract from screen buffers."""
    return f"{MARKER_START}\n{msg.to_xml()}\n{MARKER_END}"


def extract_all(buffer: str) -> List[Message]:
    """Extract all agentmux messages from a terminal buffer."""
    msgs: List[Message] = []
    idx = 0
    while True:
        start = buffer.find(MARKER_START, idx)
        if start == -1:
            break
        end = buffer.find(MARKER_END, start)
        if end == -1:
            break
        xml_chunk = buffer[start + len(MARKER_START):end].strip()
        try:
            msgs.append(Message.from_xml(xml_chunk))
        except ET.ParseError:
            pass
        idx = end + len(MARKER_END)
    return msgs
