# Third-party software and models

Vicky's own code is licensed under GPL-3.0. These parts are not included in the repository. They are downloaded when you
install or use them, and keep their own licences.

## Libraries

| Name | What it does | Licence |
| --- | --- | --- |
| [PySide6](https://pypi.org/project/PySide6-Essentials/) | Windows and drawing (Qt) | LGPL-3.0, GPL-2.0 or GPL-3.0 |
| [openai](https://pypi.org/project/openai/) | Talks to AI services | Apache-2.0 |
| [kokoro-onnx](https://pypi.org/project/kokoro-onnx/) | Runs her main voice | MIT |
| [phonemizer](https://pypi.org/project/phonemizer/) and eSpeak NG | Pronunciation, used by kokoro-onnx | GPL-3.0 |
| [supertonic](https://pypi.org/project/supertonic/) | Runs the quick voices | MIT |
| [onnx-asr](https://pypi.org/project/onnx-asr/) | Turns speech into text | MIT |
| [sounddevice](https://pypi.org/project/sounddevice/) | Speakers and microphone | MIT |
| [numpy](https://pypi.org/project/numpy/) | Fast maths | BSD-3-Clause |
| [python-dotenv](https://pypi.org/project/python-dotenv/) | Reads `.env` | BSD-3-Clause |

## Models

| Name | What it does | Licence |
| --- | --- | --- |
| Kokoro 82M | Her main voice | Apache-2.0 |
| Supertonic 3, by Supertone | The quick voices | OpenRAIL-M, which has rules about use |
| Parakeet TDT 0.6B v3, by NVIDIA | Turns speech into text | CC-BY-4.0 |
| Silero VAD | Notices when somebody speaks | MIT |
| Smart Turn v3.2, by Pipecat | Hears if a sentence is finished | BSD-2-Clause |

## Services

Weather data comes from [Open-Meteo](https://open-meteo.com) (CC-BY-4.0). Its free service is for non-commercial use.
Web search uses [Tavily](https://tavily.com) and [Wikipedia](https://www.wikipedia.org).
