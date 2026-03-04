from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import List
import xml.etree.ElementTree as ET

import requests


class HiLinkError(Exception):
    pass


@dataclass
class HiLinkMessage:
    index: int
    phone: str
    content: str
    date: str
    smstat: int


class HuaweiHiLinkSMS:
    def __init__(self, base_url: str = "http://192.168.8.1", timeout: float = 8.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def _xml_text(self, xml_data: str, tag: str) -> str:
        root = ET.fromstring(xml_data)
        node = root.find(tag)
        return node.text if node is not None and node.text is not None else ""

    def _get_session_token(self) -> tuple[str, str]:
        url = f"{self.base_url}/api/webserver/SesTokInfo"
        r = self.session.get(url, timeout=self.timeout)
        r.raise_for_status()
        ses = self._xml_text(r.text, "SesInfo")
        tok = self._xml_text(r.text, "TokInfo")
        if not ses or not tok:
            raise HiLinkError("Impossibile ottenere SessionID/Token da SesTokInfo")
        return ses, tok

    def _post_xml(self, path: str, xml_body: str) -> str:
        ses, tok = self._get_session_token()
        headers = {
            "Content-Type": "text/xml",
            "__RequestVerificationToken": tok,
            "Cookie": ses,
        }
        url = f"{self.base_url}{path}"
        r = self.session.post(url, data=xml_body.encode("utf-8"), headers=headers, timeout=self.timeout)
        r.raise_for_status()
        return r.text

    def _is_ok_response(self, xml_text: str) -> bool:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return False
        if root.tag == "response":
            return (root.text or "").strip().upper() == "OK"
        return (root.findtext("response") or "").strip().upper() == "OK"

    def send_sms(self, phone: str, text: str) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        body = f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<request>
  <Index>-1</Index>
  <Phones><Phone>{phone}</Phone></Phones>
  <Sca></Sca>
  <Content>{text}</Content>
  <Length>{len(text)}</Length>
  <Reserved>1</Reserved>
  <Date>{now}</Date>
</request>"""
        result = self._post_xml("/api/sms/send-sms", body)
        if not self._is_ok_response(result):
            raise HiLinkError(f"Invio SMS fallito: {result}")

    def list_sms(self, box_type: int = 1, read_count: int = 20, unread_preferred: int = 0) -> List[HiLinkMessage]:
        body = f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<request>
  <PageIndex>1</PageIndex>
  <ReadCount>{read_count}</ReadCount>
  <BoxType>{box_type}</BoxType>
  <SortType>0</SortType>
  <Ascending>0</Ascending>
  <UnreadPreferred>{unread_preferred}</UnreadPreferred>
</request>"""
        xml_text = self._post_xml("/api/sms/sms-list", body)
        return self._parse_sms_list(xml_text)

    def delete_sms(self, indexes: List[int]) -> None:
        tags = "".join(f"<Index>{idx}</Index>" for idx in indexes)
        body = f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<request>
  {tags}
</request>"""
        result = self._post_xml("/api/sms/delete-sms", body)
        if not self._is_ok_response(result):
            raise HiLinkError(f"Eliminazione SMS fallita: {result}")

    def _parse_sms_list(self, xml_text: str) -> List[HiLinkMessage]:
        root = ET.fromstring(xml_text)
        msgs: List[HiLinkMessage] = []
        for m in root.findall(".//Message"):
            index = int(m.findtext("Index", "0"))
            phone = m.findtext("Phone", "")
            content = m.findtext("Content", "")
            date = m.findtext("Date", "")
            smstat = int(m.findtext("Smstat", "0"))
            msgs.append(HiLinkMessage(index=index, phone=phone, content=content, date=date, smstat=smstat))
        return msgs
