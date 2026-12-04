# Korean terminal-document holdout

This is an original synthetic test set of 24 transactions, six in each of four independently drawn form families. Each transaction appears as a clean rendering and a degraded photocopy, giving 48 images. The transaction is the unit of sampling. Both views share annotations and belong to the same test partition. The four families measure transfer to these specific constructed settings. They do not estimate production prevalence.

| Family | Form and distractors |
| --- | --- |
| Veterinary vaccination | A patient band above a vaccination history table and a settlement box. Vaccine supplier, reference price, vaccination day and next appointment are separate from the issuing clinic, issue day and payment. |
| Water-meter service | A narrow work card with paired old and new meter readings. A contractor, material price and installation day accompany the administration’s payment demand and document issue details. |
| Interpreter assignment | A boxed schedule to the left of a settlement ledger. The client's name, assignment day, hourly rate and deposit compete with the issuer, document date and final bill. |
| Cemetery plot care | A marked plot diagram beside a work record. The landscaping contractor, completion date and annual fee appear separately from the issuer, issue day and charge for this visit. |

## Labels and origin

The issuer is the named organization issuing the document. The date is its printed issuance or preparation date, recorded as YYYY-MM-DD. The amount is the explicit final charge or payment for this transaction, recorded as an integer KRW string. Each family has one transaction with an unfilled issuer, one with an unfilled issue date and one with a deferred amount. The paper explicitly identifies the missing entry. All other target fields are printed. This gives 60 supported values and 12 explicit absences across 24 transactions, doubled only when counting both renderings. Dates on other events, rates, deposits and reference amounts remain distractors.

All names, activities, illustrations, fees and identifiers were constructed for this study. No external transaction records, forms or scans were used. Form concepts, labels and photocopy conditions were written independently of inference code or prediction output. Existing dataset manifests were used to check distinctness. A visual contact sheet including each form family was inspected before evaluation. No OCR was used to prepare the corpus. The original images and annotations are available under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Rendering uses the Korean faces of Noto Sans CJK and Noto Serif CJK under the [SIL Open Font License 1.1](https://openfontlicense.org/open-font-license-official-text/). Font binaries are supplied by the operating system.

## Reproduction and seal

Run `python experiments/reread_ablation/corpus/generate.py` in a complete checkout with Pillow 13.0.0 and the four Noto CJK font collections listed in `seal.json`. The generator overwrites only its own manifest, images and seal. It uses fixed transaction inputs, geometry and photocopy recipes. The degraded view uses one of three reduction factors followed by contrast loss, blur, JPEG compression and restoration to the original dimensions. Pixel coordinates use left, top, right and bottom in the original canvas. Regions carry the drawn text and include a canonical value when they support a target.

The seal hashes the generator, manifest, fonts, every image and the seven legacy manifests used for overlap checks. The generator verifies distinct family identities, document IDs, normalized transaction triples and raster SHA-256 hashes against the base manifest, unseen forms, all three column splits, selective test and selective blind partitions. It also verifies uniqueness within the holdout, matched pairs and field-to-region consistency. Changes after evaluation require a separately identified study.
