from __future__ import annotations

from dataclasses import dataclass

import structlog
from kubernetes import client, config
from kubernetes.config.config_exception import ConfigException

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class K8sClients:
    batch: client.BatchV1Api
    core: client.CoreV1Api


class K8sClientFactory:
    @staticmethod
    def build(kubeconfig_path: str | None = None) -> K8sClients:
        loaded_from = K8sClientFactory._load_config(kubeconfig_path)
        logger.info("[K8sClientFactory:build] - Kubernetes config loaded", source=loaded_from)
        return K8sClients(batch=client.BatchV1Api(), core=client.CoreV1Api())

    @staticmethod
    def _load_config(kubeconfig_path: str | None) -> str:
        try:
            config.load_incluster_config()
            return "in-cluster"
        except ConfigException:
            logger.debug(
                "[K8sClientFactory:_load_config] - In-cluster config unavailable, falling back to kubeconfig",
            )
        try:
            config.load_kube_config(config_file=kubeconfig_path)
            return f"kubeconfig:{kubeconfig_path or 'default'}"
        except ConfigException as exc:
            logger.error(
                "[K8sClientFactory:_load_config] - Failed to load kubeconfig",
                kubeconfig_path=kubeconfig_path,
                reason=str(exc),
            )
            raise
