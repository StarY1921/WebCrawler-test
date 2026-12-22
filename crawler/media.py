"""Bounded previews of user-selected tables and optional external window scaling."""
import base64
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

from lxml import etree


def table(name, content):
    if len(content) > 2_800_000:
        raise ValueError("表格预览限 2 MB。")
    raw = base64.b64decode(content, validate=True)
    rows = []
    if name.lower().endswith(".csv"):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeError:
            text = raw.decode("gb18030")
        for row in csv.reader(io.StringIO(text)):
            rows.append([v[:300] for v in row[:48]])
            if len(rows) >= 300:
                break
    elif name.lower().endswith(".xlsx"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as book:
                def xml(key):
                    if book.getinfo(key).file_size > 8_000_000:
                        raise ValueError("工作表展开后超过 8 MB。")
                    return etree.fromstring(book.read(key), etree.XMLParser(
                        resolve_entities=False, no_network=True, load_dtd=False))

                shared = []
                if "xl/sharedStrings.xml" in book.namelist():
                    shared = ["".join(x.itertext())[:300] for x in xml("xl/sharedStrings.xml")]
                sheet = next(k for k in book.namelist() if re.fullmatch(r"xl/worksheets/sheet[0-9]+[.]xml", k))
                for row in xml(sheet).iterfind(".//{*}row"):
                    values = []
                    for cell in row.iterfind("{*}c"):
                        letters = re.match("[A-Z]{1,3}", cell.get("r", ""))
                        col = 0
                        for letter in letters[0] if letters else "":
                            col = col * 26 + ord(letter) - 64
                        if col > 48 or len(values) >= 48:
                            break
                        values.extend([""] * (col - len(values) - 1))
                        value = cell.findtext("{*}v", "")
                        if cell.get("t") == "s":
                            value = shared[int(value)]
                        if cell.get("t") == "inlineStr":
                            value = "".join(cell.itertext())
                        values.append(value[:300])
                    rows.append(values)
                    if len(rows) >= 300:
                        break
        except (zipfile.BadZipFile, KeyError, IndexError, StopIteration, etree.XMLSyntaxError, RuntimeError) as exc:
            raise ValueError("无法打开工作表，请使用未加密的 XLSX 文件。") from exc
    if not rows:
        raise ValueError("没有可预览的行。")
    return {"rows": rows}


def magpie(start):
    if os.name != "nt":
        return {"available": False}
    try:
        config = Path(os.environ["LOCALAPPDATA"]) / "STARRY" / "magpie.json"
        item = json.loads(config.read_text("utf8"))
        app = Path(item["path"])
        if app.name != "Magpie.exe" or not app.is_absolute() or not app.is_file():
            return {"available": False}
        if start:
            if hashlib.sha256(app.read_bytes()).hexdigest() != item["sha256"]:
                raise ValueError("Magpie 已更改，请重新核对版本。")
            subprocess.Popen([str(app)], cwd=app.parent, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"available": True}
    except (KeyError, OSError, json.JSONDecodeError, TypeError):
        return {"available": False}



# Static Windows command. The selected audio is passed only through stdin.
_SPEECH = """$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$rec=New-Object System.Speech.Recognition.SpeechRecognitionEngine
$stream=New-Object System.IO.MemoryStream
try {
    [Console]::OpenStandardInput().CopyTo($stream)
    $stream.Position=0
    $rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
    $rec.SetInputToAudioStream($stream,(New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,16,1)))
    [Console]::OutputEncoding=[Text.Encoding]::UTF8
    for($i=0;$i -lt 40;$i++){
        $part=$rec.Recognize([TimeSpan]::FromSeconds(24))
        if(!$part){break}
        [Console]::WriteLine($part.Text)
    }
} finally {$rec.Dispose();$stream.Dispose()}"""


def transcribe(content):
    if os.name != "nt" or len(content) > 1_024_000:
        raise ValueError("无法处理该音频片段。")
    system = Path(os.environ["SystemRoot"]) / "System32"
    shell = system / "WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-Command", _SPEECH],
            input=base64.b64decode(content, validate=True), cwd=system, capture_output=True,
            timeout=60, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return {"text": result.stdout.decode("utf-8-sig").strip()}
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("系统语音识别不可用，请检查 Windows 语音语言包或加载字幕。") from exc
