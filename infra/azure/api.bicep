param name string
param config object
param managed object
param frontendOrigin string
@description('Single allowed CIDR, or empty for public ingress.')
param testerCidr string = ''
@secure()
param signingKey string
@secure()
param database string
@secure()
param registryToken string
@secure()
param openrouterApiKey string = ''
@secure()
@description('When set, Groq serves generation and takes precedence over OpenRouter.')
param groqApiKey string = ''
@description('Extra comma-separated CORS origins, such as a local browser origin.')
param extraOrigins string = ''
param googleClientId string = ''
@secure()
param googleClientSecret string = ''
@secure()
@description('Master keys that seal users\' own API keys: "version:base64(32 bytes)", newest first. Empty turns personal keys off.')
param providerKeySecrets string = ''

var google = !empty(googleClientId) && !empty(googleClientSecret)
var callback = 'https://${name}.${config.domain}/auth/google/callback'

// Groq free limits for GPT-OSS 20B are about 30/min and 1,000/day. OpenRouter free models allow 50/day.
var providerEnv = !empty(groqApiKey) ? [
  { name: 'LLM_PROVIDER', value: 'groq' }
  { name: 'GROQ_API_KEY', secretRef: 'groq-api-key' }
  { name: 'GROQ_MODEL', value: 'openai/gpt-oss-20b' }
  { name: 'PROVIDER_RPM', value: '24' }
  { name: 'PROVIDER_RPD', value: '800' }
] : !empty(openrouterApiKey) ? [
  { name: 'LLM_PROVIDER', value: 'openrouter' }
  { name: 'OPENROUTER_API_KEY', secretRef: 'openrouter-api-key' }
  { name: 'PROVIDER_RPD', value: '40' }
] : []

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
        ipSecurityRestrictions: empty(testerCidr) ? [] : [{ name: 'pilot', action: 'Allow', ipAddressRange: testerCidr }]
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
      ], empty(groqApiKey) ? [] : [
        { name: 'groq-api-key', value: groqApiKey }
      ], google ? [
        { name: 'google-client-secret', value: googleClientSecret }
      ] : [], empty(providerKeySecrets) ? [] : [
        { name: 'provider-keys', value: providerKeySecrets }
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
          { name: 'CORS_ORIGINS', value: empty(extraOrigins) ? frontendOrigin : '${frontendOrigin},${extraOrigins}' }
        ], providerEnv, google ? [
          { name: 'GOOGLE_CLIENT_ID', value: googleClientId }
          { name: 'GOOGLE_CLIENT_SECRET', secretRef: 'google-client-secret' }
          { name: 'GOOGLE_REDIRECT_URI', value: callback }
        ] : [], empty(providerKeySecrets) ? [] : [
          { name: 'PROVIDER_KEY_SECRETS', secretRef: 'provider-keys' }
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
