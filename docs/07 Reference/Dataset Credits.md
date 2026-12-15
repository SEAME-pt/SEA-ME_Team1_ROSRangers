---
title: Dataset Credits
type: reference
status: active
date: 2026-12-15
updated: 2026-12-15
project: SEA autonomous drone
tags:
  - perception
  - dataset
---

# Dataset Credits

The datasets chosen first to train the road detector ([[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.2) and who made them. All four are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), which asks us to name the authors, link the licence and say what we changed. Copy the rows of the datasets a model was trained on into its model card. Add a row here before using another dataset.

| Dataset | Authors | Our changes |
| --- | --- | --- |
| [IRD-Dataset](https://doi.org/10.5281/zenodo.21370736) ([paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC13594960)) | Zainab J. Ahmed, Hussein K. Khafaji | None yet. Planned: crack types merged into `crack`, speed bump labels dropped |
| [UAVVaste](https://zenodo.org/records/8214061) ([paper](https://www.mdpi.com/2072-4292/13/5/965)) | Marek Kraft, Mateusz Piechocki, Bartosz Ptak, Krzysztof Walas | None yet. Planned: `rubbish` renamed to `debris` |
| SODA, Small Objects from Different Altitudes ([train/val](https://universe.roboflow.com/danielpisani/soda-train-val-set), [test](https://universe.roboflow.com/danielpisani/soda-test-set)) | Daniel Pisani | None yet. Planned: all classes merged into `debris` |
| [TRANSSET](https://doi.org/10.6084/m9.figshare.26082217) | Tewodros Gebre, Quincy Blackston, Leila Hashemi-Beni | None yet. Planned: 8 vehicle types merged into `vehicle` |

The SODA licence is stated on the author's Roboflow pages only, not on GitHub. Dot99 keeps screenshots of it, taken by 2026-12-15.

## SODA citation

The Roboflow pages ask for this BibTeX in a research paper:

```bibtex
@misc{ soda-train-val-set_dataset,
  title = { SODA-TRAIN-VAL-SET Dataset },
  type = { Open Source Dataset },
  author = { DanielPisani },
  howpublished = { \url{ https://universe.roboflow.com/danielpisani/soda-train-val-set } },
  url = { https://universe.roboflow.com/danielpisani/soda-train-val-set },
  journal = { Roboflow Universe },
  publisher = { Roboflow },
  year = { 2024 },
  month = { mar },
  note = { visited on 2026-12-15 },
}

@misc{ soda-test-set_dataset,
  title = { SODA-TEST-SET Dataset },
  type = { Open Source Dataset },
  author = { DanielPisani },
  howpublished = { \url{ https://universe.roboflow.com/danielpisani/soda-test-set } },
  url = { https://universe.roboflow.com/danielpisani/soda-test-set },
  journal = { Roboflow Universe },
  publisher = { Roboflow },
  year = { 2024 },
  month = { jan },
  note = { visited on 2026-12-15 },
}
```

## Glossary

| Term | Meaning |
| --- | --- |
| **BibTeX** | A text format for citing sources in papers. |
| **CC BY 4.0** | Creative Commons Attribution licence: free to use and change, if the authors are credited, the licence is linked and changes are stated. |
| **Model card** | A short document with a trained model: its data, training settings and measured accuracy. |
