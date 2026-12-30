# מקורות והפניות

## המנועים הפעילים

- [3D-Speaker](https://github.com/modelscope/3D-Speaker) של ModelScope. המודל [CAM++ Advanced](https://www.modelscope.cn/models/iic/speech_campplus_sv_zh_en_16k-common_advanced) משתמש בקלט 16 kHz. ההמרה ל־ONNX ועיבוד תכונות הדיבור מגיעים מ־[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models). רישיון הקוד של 3D-Speaker שמור ב־`models/cam.LICENSE`.
- [ReDimNet2](https://github.com/PalabraAI/redimnet2) מאת Palabra.ai, דגם B3 Vox2 LM. [גרסת ONNX של Ne0x Labs](https://huggingface.co/ne0xlabs/redimnet2-onnx) כוללת את עיבוד השמע בגרף. [מאמר השיטה](https://arxiv.org/abs/2603.11841). רישיון MIT ב־`models/red.LICENSE`.
- [pyannote segmentation 3.0](https://huggingface.co/pyannote/segmentation-3.0), מאת CNRS ו־pyannote. גרסת FP32 ציבורית מתוך [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-segmentation-models), עם רישיון MIT ב־`models/pyannote.LICENSE`. ההרצה כאן על חלונות קצרים מהחלון הרגיל של המודל היא התאמה ניסויית.
- [Conv-TasNet של Joris Cosentino ושות׳](https://huggingface.co/JorisCos/ConvTasNet_Libri2Mix_sepclean_16k) על Libri2Mix, בשימוש דרך [המרת ONNX של welcomyou](https://huggingface.co/welcomyou/convtasnet-libri2mix-16k-onnx). משקלי ההמרה נשמרו ללא שינוי כ־`tas.onnx` תחת [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). רישיון הקוד של [Asteroid](https://github.com/asteroid-team/asteroid) מצורף בנפרד.
- [ONNX Runtime](https://github.com/microsoft/onnxruntime) ו־[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) מבצעים את ההסקה המקומית. רשימת גרסאות ב־`requirements.txt`. הפניות מדויקות וחתימות SHA-256 של המודלים נכללות ב־`models/manifest.json`.

## מודלים להשוואה בלבד

[WeSpeaker](https://github.com/wenet-e2e/wespeaker) בדגמי ResNet293 LM ו־CAM++ LM, וכן ERes2NetV2 של 3D-Speaker, נבדקו על אותו מדגם פיתוח. [Reverb v1](https://huggingface.co/Revai/reverb-diarization-v1) נבדק לזיהוי חפיפה במסגרת ניסוי, וכפוף לרישיון נפרד לשימוש שאינו בסביבת ייצור. המשקלים של ארבעת אלה אינם נחוצים להרצת המערכת. פקודת המחקר מורידה אותם במפורש.

בבדיקת מהירות ראשונית של [MossFormer2](https://huggingface.co/iazShadow/mossformer2-ss-16k-onnx) בגרסת FP32 על CPU, חלון של 24,584 דגימות לקח כ־2.11–2.19 שניות בשמונה תהליכונים. בדיקת Conv-TasNet על 24,000 דגימות נמשכה כ־53–76 מילישניות בשמונה תהליכונים. מדידות קצרות אלה נועדו לסנן מנועים לפי מהירות. איכות ההפרדה של שניהם לא הושוותה ישירות.

## נתוני הבדיקה

- [LibriSpeech test-clean](https://www.openslr.org/12/) מאת Vassil Panayotov ושות׳, 2014, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). קטעי ההדגמה נחתכו מקבצי המקור, חלקם עורבבו או הופרדו ועוצמתם הותאמה. מיפוי קטעים ב־`demo/sources.json`. רישיון המקור ב־`demo/LICENSE.txt`.
- [FLEURS](https://huggingface.co/datasets/google/fleurs) מאת Google, פיצול הבדיקה בעברית he_il, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). נלקחו 2.5 שניות ממרכז כל קובץ ארוך דיו. קטעים אלה שימשו רק לבדיקת דחיית דיבור מחוץ למאגר. הקולות לא נרשמו במאגר.

למודלים, לקוד ולנתוני האימון יש תנאים נפרדים. לפני הפצה או שילוב במוצר יש לבדוק את התנאים של כל רכיב מול היישום המתוכנן.

## Studio · Conference Room

* [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/), McCowan, Carletta et al., The AMI Meeting Corpus (2005). [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). הדוגמאות מחולצות ממיקרופון המרחק היחיד Array1-01 בגרסת [diarizers-community/ami](https://huggingface.co/datasets/diarizers-community/ami), תצורת sdm, מחיצת test. תיוגי הדיבור לפי [AMI-diarization-setup](https://github.com/BUTSpeechFIT/AMI-diarization-setup) מאת Landini ואחרים. חלק מהישיבות מבוססות על תרחיש של צוות תכנון. המשתתפים הם אנשים אמיתיים.
* [ICSI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/icsi/), Janin et al., The ICSI Meeting Corpus (2003). גרסת [Signals and Annotations](https://huggingface.co/datasets/ggfox00000/dia-ICSIMeetingCorpus-all) עם ייחוס CC BY 4.0. השתמשנו ב־interaction.wav שמערבב מיקרופונים קרובים ובזמני המילים לפי משתתף. לשני המאגרים בוצע חיתוך בלבד עבור שמיעת מפגש. אין פרסום מחדש של ההקלטות או הטקסט.
* [Silero VAD](https://github.com/snakers4/silero-vad) של Silero Team, רישיון MIT בקובץ models/silero.LICENSE. מקור מודל ONNX והגרסה המדויקת רשומים ב־models/manifest.json. מודלי העזר ב־room.json וב־presence.json מכילים מקדמי רגרסיה שנלמדו כאן מתוויות פעילות בלבד. הם אינם כוללים וקטורי קול.


### VoiceLab 1.4

The local Conv-TasNet FP32 graph above supplies all 5,001,265 parameters of `models/tas.f32`. [pack_separator.py](../pack_separator.py) checks the source model digest and rearranges its existing tensors. The build helper needs the ONNX reader only when regenerating that file. No retraining or quantization is used. [Love](../core/separator.blood) schedules the encoder, 24 temporal blocks, residuals, masks and decoder. [The macOS adapter](../core/accelerate.c) provides Apple Accelerate matrix operations, SIMD vector kernels and a two-part dispatch loop. The original graph runs on other input lengths or if the packed weights are unavailable. The graph and vector kernels have different floating-point reduction orders.

The [Love resource policy](../core/resources.blood) is exposed through the same C ABI as the classifier. Python bridges the existing ONNX and sherpa models, PCM and SQLite. The [process adapter](../resource_guard.py) uses psutil, libproc and POSIX process groups for macOS measurements, lifetime management and signal delivery. [Measurements and limits](POWER.md).

