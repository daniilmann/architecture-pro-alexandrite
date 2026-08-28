# Jaeger в Minikube с сервисами

## Описание

В папке находится MVP для задания 3.1:

- `service-a` принимает REST-запрос;
- `service-a` вызывает `service-b`;
- оба сервиса используют OpenTelemetry SDK;
- вызов A -> B попадает в один trace;
- traces отправляются в Jaeger через OpenTelemetry HTTP exporter.

## Требования

- Python 3.11+ для локальной проверки;
- Minikube;
- kubectl;
- Docker.

## Локальная проверка без Kubernetes

```bash
cd v1/Task3
python3 -m venv .venv
. .venv/bin/activate
pip install -r services/service-a/requirements.txt -r services/service-b/requirements.txt
python tests/check_services.py
```

Проверка запускает оба сервиса локально, вызывает `service-a` и проверяет, что `service-b` получил тот же `trace_id`.

## Запуск в Minikube

### 1. Запуск Minikube

```bash
minikube start --addons=ingress
```

### 2. Установка cert-manager

```bash
kubectl apply -f https://github.com/cert-manager/cert-manager/releases/download/v1.13.3/cert-manager.yaml
```

### 3. Развёртывание Jaeger

```bash
kubectl create namespace observability
kubectl create -f https://github.com/jaegertracing/jaeger-operator/releases/download/v1.51.0/jaeger-operator.yaml -n observability
kubectl apply -f k8s/jaeger-instance.yaml
```

### 4. Сборка и деплой сервисов

```bash
minikube image build -t service-a:latest services/service-a/
minikube image build -t service-b:latest services/service-b/
kubectl apply -f k8s/services.yaml
```

## Проверка в Kubernetes

```bash
kubectl exec service-a-657cc47884-g6n6l -- python -c 'import urllib.request; print(urllib.request.urlopen("http://service-a:8080?order_id=order-k8s-1", timeout=10).read().decode())'
```

Результат проверки в minikube-профиле `alexandrite-task3`: `service-a` вызвал `service-b`, оба сервиса вернули один `trace_id`:

```text
75e5ed4b12051fb02fff9bf3dd836d46
```

Примечание по совместимости: учебный манифест Jaeger operator 1.51.0 содержит sidecar `gcr.io/kubebuilder/kube-rbac-proxy:v0.13.1`, который не скачался в текущем кластере. Для локальной проверки из deployment `jaeger-operator` был удалён только этот sidecar. Основной контейнер `quay.io/jaegertracing/jaeger-operator:1.51.0` остался и создал Jaeger CR.

## Jaeger UI

```bash
kubectl port-forward svc/simplest-query 16686:16686
```

Откройте в браузере: http://localhost:16686

В Jaeger выберите сервис `service-a` и найдите trace, где есть spans `GET / service-a`, `call service-b` и `GET / service-b`.

В этой папке есть реальный скриншот [jaeger-trace-screenshot.png](jaeger-trace-screenshot.png). Он получен из Jaeger UI в Kubernetes через `kubectl port-forward svc/simplest-query 16686:16686`. На скриншоте trace `75e5ed4b12051fb02fff9bf3dd836d46` со spans `GET / service-a`, `call service-b` и `GET / service-b`.
