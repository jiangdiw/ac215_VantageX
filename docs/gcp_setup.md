# GCP Setup

| Item | Value |
|---|---|
| Project name | `VantageX - AC 215` |
| Project ID | `vantagex-ac-215` |
| Organization | `harvard.edu` |
| Bucket | `gs://vantagex-ac215-data` (us multi-region, Standard, uniform access, public access prevention on) |
| DVC remote | `gs://vantagex-ac215-data/dvc_store` |

## Status
- [x] Project created, billing linked
- [x] Bucket + `dvc_store/` created
- [ ] Budget alert
- [ ] Team members added to IAM: 5 members, all Owner (2 invites pending acceptance)
- [ ] APIs enabled: Artifact Registry, Cloud Run Admin, Compute Engine
- [x] Local auth: `gcloud auth login`, `gcloud config set project vantagex-ac-215`, `gcloud auth application-default login`
- [x] DVC remote configured in repo (`gcs`, default)

## New member setup
```bash
brew install --cask google-cloud-sdk
gcloud auth login
gcloud auth application-default login
gcloud config set project vantagex-ac-215
uv tool install "dvc[gs]"
dvc pull
```

## Notes
- No service account keys in the repo. Never commit credentials.
- DVC authenticates with Application Default Credentials.
