# MS5: Kubernetes deployment and scaling

The web app and the trend API run on a Google Kubernetes Engine cluster with a public address. This page says what
runs where, how to deploy it, and shows a manual scaling run with the commands and their output.

## What runs where

| Part | Where | Notes |
|---|---|---|
| Web app (`src/frontend`) | GKE: Deployment `web`, 2 replicas, Service `web` (external load balancer) | Public at **http://136.111.68.51** |
| Trend API (`src/trend_api`) | GKE: Deployment `trend-api`, 1 replica, Service `trend-api` (ClusterIP) | Called by the web app inside the cluster |
| ML API + Chroma | VM `vantagex-ml` (unchanged) | Pods call `http://10.128.0.2:8080` over the VPC |
| Postgres | Cloud SQL `vantagex-db` (unchanged) | Cloud SQL connector + IAM auth through Workload Identity |

| Setting | Value |
|---|---|
| Cluster | `vantagex-gke` (GKE Autopilot, region `us-central1`, project `vantagex-ac-215`) |
| Namespace | `vantagex` |
| Manifests | [`deploy/k8s/`](../../deploy/k8s) (kustomize: `kubectl apply -k deploy/k8s`) |
| Images | `us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/<component>:<git short sha>` (`web`, `trend-api`) |
| Container names | `web` in Deployment `web`, `trend-api` in Deployment `trend-api` |

The Cloud Run services stay up as before; the cluster is a second deployment of the same images against the same
database, so an account works on both addresses.

## Deploy

```bash
make k8s-setup                      # one-time, see deploy/k8s/setup.sh
make web-image                      # builds web:<git sha> with Cloud Build
make k8s-deploy WEB_TAG=<git sha>   # apply, set the image, wait for the rollout
make k8s-status
```

`make k8s-deploy` without a tag applies the tags pinned in `deploy/k8s/kustomization.yaml`. A deploy from CI is
`kubectl apply -k deploy/k8s` followed by
`kubectl -n vantagex set image deployment/web web=<registry>/web:<sha>` and
`kubectl -n vantagex rollout status deployment/web`. Updates roll one pod at a time (`maxUnavailable: 0`), and a pod
receives traffic only after `/api/health` answers.

Identity and secrets: the Kubernetes service accounts `web` and `trend-api` are bound to the Google service accounts
`vantagex-web` and `vantagex-trend-api` (Workload Identity), so pods have the same rights as on Cloud Run and no key
files. `setup.sh` copies the web app's secrets from Secret Manager into the Kubernetes Secret `web-secrets`; nothing
secret is in git.

## Scaling demonstration

Run on 2026-12-12 (UTC) against the live cluster: the web app goes from 2 replicas to 4, answers requests, goes down
to 1, and returns to 2. `make k8s-scale REPLICAS=<n>` runs `kubectl scale` and waits for the rollout.

```console
$ date -u
Sat Dec 12 00:26:56 UTC 2026

$ kubectl -n vantagex get deployment web
NAME   READY   UP-TO-DATE   AVAILABLE   AGE
web    2/2     2            2           7m37s

$ kubectl -n vantagex get pods -l component=web -o wide
NAME                  READY   STATUS    RESTARTS   AGE     IP             NODE
web-5b6667c97-l7ctr   1/1     Running   0          7m37s   10.90.128.14   gk3-vantagex-gke-nap-1qllvqky-d12f104d-xnqw
web-5b6667c97-pkk96   1/1     Running   0          7m37s   10.90.128.16   gk3-vantagex-gke-nap-1qllvqky-d12f104d-xnqw

$ make k8s-scale REPLICAS=4
kubectl -n vantagex scale deployment/web --replicas=4
deployment.apps/web scaled
kubectl -n vantagex rollout status deployment/web --timeout=300s
Waiting for deployment "web" rollout to finish: 2 of 4 updated replicas are available...
Waiting for deployment "web" rollout to finish: 3 of 4 updated replicas are available...
deployment "web" successfully rolled out

$ kubectl -n vantagex get deployment web
NAME   READY   UP-TO-DATE   AVAILABLE   AGE
web    4/4     4            4           7m53s

$ kubectl -n vantagex get pods -l component=web -o wide
NAME                  READY   STATUS    RESTARTS   AGE     IP              NODE
web-5b6667c97-4gnfz   1/1     Running   0          15s     10.90.128.133   gk3-vantagex-gke-nap-1qllvqky-e1ddb67a-s4cj
web-5b6667c97-59xwx   1/1     Running   0          15s     10.90.128.132   gk3-vantagex-gke-nap-1qllvqky-e1ddb67a-s4cj
web-5b6667c97-l7ctr   1/1     Running   0          7m53s   10.90.128.14    gk3-vantagex-gke-nap-1qllvqky-d12f104d-xnqw
web-5b6667c97-pkk96   1/1     Running   0          7m53s   10.90.128.16    gk3-vantagex-gke-nap-1qllvqky-d12f104d-xnqw

$ for i in 1 2 3 4 5 6 7 8; do curl -s -w '  %{http_code}\n' http://136.111.68.51/api/health; done
{"status":"ok"}  200
{"status":"ok"}  200
{"status":"ok"}  200
{"status":"ok"}  200
{"status":"ok"}  200
{"status":"ok"}  200
{"status":"ok"}  200
{"status":"ok"}  200

$ make k8s-scale REPLICAS=1
kubectl -n vantagex scale deployment/web --replicas=1
deployment.apps/web scaled
kubectl -n vantagex rollout status deployment/web --timeout=300s
deployment "web" successfully rolled out

$ kubectl -n vantagex get pods -l component=web -o wide
NAME                  READY   STATUS    RESTARTS   AGE     IP              NODE
web-5b6667c97-4gnfz   0/1     Error     0          18s     10.90.128.133   gk3-vantagex-gke-nap-1qllvqky-e1ddb67a-s4cj
web-5b6667c97-59xwx   0/1     Error     0          18s     10.90.128.132   gk3-vantagex-gke-nap-1qllvqky-e1ddb67a-s4cj
web-5b6667c97-l7ctr   1/1     Running   0          7m56s   10.90.128.14    gk3-vantagex-gke-nap-1qllvqky-d12f104d-xnqw

$ curl -s -w ' %{http_code}' http://136.111.68.51/api/health
{"status":"ok"} 200

$ make k8s-scale REPLICAS=2
kubectl -n vantagex scale deployment/web --replicas=2
deployment.apps/web scaled
kubectl -n vantagex rollout status deployment/web --timeout=300s
Waiting for deployment "web" rollout to finish: 1 of 2 updated replicas are available...
deployment "web" successfully rolled out

$ kubectl -n vantagex get deployment web
NAME   READY   UP-TO-DATE   AVAILABLE   AGE
web    2/2     2            2           8m4s

$ kubectl -n vantagex get events --field-selector involvedObject.name=web,reason=ScalingReplicaSet --sort-by=.lastTimestamp
LAST SEEN   TYPE     REASON              OBJECT           MESSAGE
8m4s        Normal   ScalingReplicaSet   deployment/web   Scaled up replica set web-5b6667c97 from 0 to 2
26s         Normal   ScalingReplicaSet   deployment/web   Scaled up replica set web-5b6667c97 from 2 to 4
9s          Normal   ScalingReplicaSet   deployment/web   Scaled down replica set web-5b6667c97 from 4 to 1
7s          Normal   ScalingReplicaSet   deployment/web   Scaled up replica set web-5b6667c97 from 1 to 2
$ date -u
Sat Dec 12 00:27:24 UTC 2026
```

What the output shows:

- **Scale up (2 → 4):** two new pods start and become ready in about 15 seconds; Autopilot adds a node for them
  (`…e1ddb67a-s4cj`), without any node management on our side.
- **Serving while scaled:** all 8 requests to the public address return 200.
- **Scale down (4 → 1):** the extra pods are stopped (they show `Error` for a moment because the Node.js process
  exits on SIGTERM) and the public address keeps answering from the remaining pod.
- **Back to 2:** the deployment returns to its declared size; the `ScalingReplicaSet` events list every step.

## Checked after the deploy

- `http://136.111.68.51/api/health` returns `{"status":"ok"}`.
- Signing in to the demo workspace on the cluster address opens the Overview with the stored draft runs (database
  reached with IAM auth) and the trend radar (trend API reached inside the cluster).
- From a web pod, `http://trend-api.vantagex.svc.cluster.local/health` and `http://10.128.0.2:8080/health` both answer.

## Limits

- The public address is plain http on an IP. Google sign-in is therefore off on the cluster (Google accepts only an
  https callback on a domain name); email sign-in and the demo workspace work. A domain with a managed certificate
  would lift this.
- The ML API and Chroma are not on the cluster; when VM `vantagex-ml` is stopped, similar-post search and drafting
  return errors on both addresses.
- Scaling is manual. An autoscaler (HPA on CPU) is one manifest away but was not needed for the demonstration.
