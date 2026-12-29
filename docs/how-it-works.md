# How it works

For the full architecture, see the [design document](design.md).

## Answers

The agent retrieves the top matching chunks, prepends any stored facts, and
instructs the model to answer only from that context. Temperature defaults to
`0.0` so it quotes rather than paraphrases. If the answer is not in your
documents, it should say so instead of guessing.

## Sources

The source line is computed from the answer, not written by the model. Identifiers
in the reply are matched back against the retrieved text to find which file actually
contains them, so a small model cannot mislabel it. Nothing is cited when the
answer isn't in your documents; Cogdex replies "I couldn't find that in your
indexed documents."

Every name, number, date and code in an answer the model writes is then looked up in the
documents it came from. A line that states something they do not print is left out, and
if that is the answer itself, Cogdex says it couldn't find it. Letters and other new text
are not checked. The check cannot judge an ordinary word, or a printed value given the
wrong label, so compare anything important with the document.

Asked about one place, Cogdex does not give what is printed for another: the cabin's wifi
password is not the one at home.

An amount is compared with the label printed beside it, so a lease's rent is not given as its
deposit. If the page gives one other amount for what was asked, that one is used.

Asked for one fact, Cogdex gives that fact and leaves out what the model wrote after it,
unless that adds to the answer or limits it. Lists, summaries and letters are not cut.

A value printed beside its label, on any kind of document, is read from the page without the
model: "Policy number", "Due date", "DL". Every word of the question has to be the label, the
kind of document or the person, and only one value may fit. Otherwise the model answers, and
its answer is checked as described here. A value you corrected when saving it is used instead.

I-94 numbers, visa types and the address in an Indian passport are copied from the
document without the model.

Choosing a source opens the document beside the answer. Choosing one in Home, Documents or
Expiry dates opens it beside the list. macOS draws PDFs, photos and
scans as they look in Preview; other files are shown as text. Only documents already in
Cogdex can be shown.

## Passports

OCR reads a passport bio-data page badly, because the Hindi and English labels sit in
two interleaved columns and come out shuffled:

```
41le ./ Passport No.
IND
84414 / Surname
N 1234567
```

The label lands next to the country code and the real number appears under "Surname",
which is enough to make a small model answer with nonsense. So Cogdex does not ask it
to untangle that. The MRZ across the foot of the page is printed in OCR-B to be
machine-read and every field carries a check digit, so it is decoded at ingest time
and prepended to the page:

```
PASSPORT DETAILS (decoded from the machine-readable zone, check digits verified):
Full name: KEVIN MARLOW
Passport number: N1234567
Nationality: IND
Sex: F
Date of birth: 1992-03-18
Date of expiry: 2031-06-11
```

Dates come out in ISO form, so the DD/MM versus MM/DD ambiguity never arises for
passports. A field whose check digit fails is dropped rather than guessed, and if the
passport number itself fails nothing is emitted at all. Only TD3 (the two-line, 
44-character passport layout) is decoded; ID-card layouts TD1 and TD2 are not.

A scan often cuts off some of the `<` filler that ends each line. Such a line is still
decoded if the passport number and the birth date both pass their check digits.
A first letter OCR dropped is put back from the number printed on the page, if all three
check digits then pass.
Without coded lines, and on visas, licences and I-797 notices, the details printed beside
their labels are offered. A number that is unclear is left blank.

A visa, an approval notice and a passport each have an expiry date, so the date in an
answer about a passport, visa or driver's licence is checked against that kind of
document. If it came from another one, Cogdex gives the right document's date, or says
it could not find one.

## Dates

Ask for an age or whether something has expired and you get a real answer:

```
You: how old is Dylan?

Cogdex: Dylan is 40 years old. [Source: Dylan_Passport.pdf]

You: has Dylan's passport expired?

Cogdex: No, Dylan's passport has not expired. Source: Dylan_Passport.pdf
```

Small local models are bad at date arithmetic — they subtract years to get an age
even when the birthday has not happened yet, and they call a future expiry date
"expired". So Cogdex does not let the model do the maths. Every date in the
retrieved text is parsed in Python, measured against today, and handed over
pre-calculated:

```
DATE REFERENCE (already calculated for you, do not do date maths yourself):
- "05/09/1985" = 05 September 1985 (40 years 10 months ago, so a person born then is 40 years old); if that document writes dates month-first it is instead 09 May 1985 (41 years 2 months ago, so a person born then is 41 years old)
- "19/05/2027" = 19 May 2027 (9 months from now, so it has not passed yet)
```

`DD/MM/YYYY`, `MM/DD/YYYY`, `YYYY-MM-DD`, `15 JAN 2024`, and `March 4, 2001` are
all recognised. A numeric date such as 03/12/2029 is read the way its own document
writes dates: another date on the page that only works one way (24/12/2019) decides
it, then the country the document is from. If the page gives no clue at all, the
region set on the Mac decides, and the other reading is shown to the model as well.
