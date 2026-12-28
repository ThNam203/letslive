package discovery

import (
	"context"
	"fmt"
	"math/rand"
	"net"
	"strings"
)

// KubernetesRegistry finds services through cluster DNS instead of a registry
// server. Kubernetes already tracks which pods are ready behind each Service,
// so registering is a no-op, and a lookup asks for the SRV record of the
// Service's port named "http" (_http._tcp.<service>), which also yields the
// port, so callers keep getting "host:port" as they do from Consul.
type KubernetesRegistry struct {
	resolver *net.Resolver
	portName string
}

func NewKubernetesRegistry() *KubernetesRegistry {
	return &KubernetesRegistry{resolver: net.DefaultResolver, portName: "http"}
}

func (r *KubernetesRegistry) Register(ctx context.Context, hostPort string, serviceHealthCheckURL string, serviceName string, instanceId string, tags []string) error {
	return nil
}

func (r *KubernetesRegistry) Deregister(ctx context.Context, serviceName string, instanceId string) error {
	return nil
}

func (r *KubernetesRegistry) ServiceAddresses(ctx context.Context, serviceName string) ([]string, error) {
	// a bare service name resolves through the pod's DNS search list, so the
	// same name works in every namespace (staging, prod)
	_, records, err := r.resolver.LookupSRV(ctx, r.portName, "tcp", serviceName)
	if err != nil {
		return nil, fmt.Errorf("lookup _%s._tcp.%s: %w", r.portName, serviceName, err)
	}
	if len(records) == 0 {
		return nil, ErrNotFound
	}

	res := make([]string, 0, len(records))
	for _, rec := range records {
		res = append(res, fmt.Sprintf("%s:%d", strings.TrimSuffix(rec.Target, "."), rec.Port))
	}
	return res, nil
}

func (r *KubernetesRegistry) ServiceAddress(ctx context.Context, serviceName string) (string, error) {
	addrs, err := r.ServiceAddresses(ctx, serviceName)
	if err != nil {
		return "", err
	}
	return addrs[rand.Intn(len(addrs))], nil
}
