param name string
param config object
param managed object
param frontendOrigin string
param testerCidr string
@secure()
param signingKey string
@secure()
param database string
@secure()
param registryToken string
@secure()
param openrouterApiKey string = ''

var probes = [
  { type: 'Startup', path: '/startup', seconds: 5, failures: 30 }
  { type: 'Readiness', path: '/ready', seconds: 5, failures: 3 }
  { type: 'Liveness', path: '/health', seconds: 30, failures: 3 }
]

resource api 'Microsoft.App/containerApps@2025-07-01' = {
  name: name
  location: config.location
  tags: config.tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${managed.id}': {} }
  }
  properties: {
    environmentId: config.environment
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        ipSecurityRestrictions: [{ name: 'pilot', action: 'Allow', ipAddressRange: testerCidr }]
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      secrets: concat([
        { name: 'db', value: database }
        { name: 'signing', value: signingKey }
        { name: 'pull', value: registryToken }
      ], empty(openrouterApiKey) ? [] : [
        { name: 'openrouter-api-key', value: openrouterApiKey }
      ])
      registries: [{ server: 'ghcr.io', username: config.registryUser, passwordSecretRef: 'pull' }]
    }
    template: {
      containers: [{
        name: 'api'
        image: config.image
        resources: { cpu: json('2.0'), memory: '4Gi' }
        env: concat(config.controls, [
          { name: 'DATABASE_URL', secretRef: 'db' }
          { name: 'SECRET_KEY', secretRef: 'signing' }
          { name: 'AUTO_MIGRATE', value: 'false' }
          { name: 'AZURE_ACCOUNT', value: config.account }
          { name: 'AZURE_CLIENT_ID', value: managed.clientId }
          { name: 'STORAGE_BACKEND', value: 'azure' }
          { name: 'QUEUE_BACKEND', value: 'azure' }
          { name: 'WARM_MODELS', value: 'true' }
          { name: 'TELEMETRY', value: 'true' }
          { name: 'FRONTEND_URL', value: frontendOrigin }
          { name: 'CORS_ORIGINS', value: frontendOrigin }
        ], empty(openrouterApiKey) ? [] : [
          { name: 'LLM_PROVIDER', value: 'openrouter' }
          { name: 'OPENROUTER_API_KEY', secretRef: 'openrouter-api-key' }
          { name: 'PROVIDER_RPD', value: '40' }
        ])
        probes: [for probe in probes: {
          type: probe.type
          httpGet: { path: probe.path, port: 8000 }
          periodSeconds: probe.seconds
          failureThreshold: probe.failures
          timeoutSeconds: 3
        }]
      }]
      scale: {
        minReplicas: 0
        maxReplicas: 1
        rules: [{
          name: 'http'
          http: { metadata: { concurrentRequests: '2' } }
        }]
      }
    }
  }
}
