param name string
param config object
@allowed(['worker', 'repair'])
param role string
param managed object
param scaler string
@secure()
param database string
@secure()
param registryToken string

var worker = role == 'worker'
var event = {
  eventTriggerConfig: {
    parallelism: 1
    replicaCompletionCount: 1
    scale: {
      minExecutions: 0
      maxExecutions: 1
      pollingInterval: 10
      rules: [{
        name: 'ingest'
        type: 'azure-queue'
        identity: scaler
        metadata: {
          accountName: config.account
          queueName: 'ingest'
          queueLength: '1'
        }
      }]
    }
  }
}
var scheduled = {
  scheduleTriggerConfig: {
    parallelism: 1
    replicaCompletionCount: 1
    cronExpression: '0 */6 * * *'
  }
}

resource job 'Microsoft.App/jobs@2025-07-01' = {
  name: name
  location: config.location
  tags: config.tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: union({ '${managed.id}': {} }, worker ? { '${scaler}': {} } : {})
  }
  properties: {
    environmentId: config.environment
    workloadProfileName: 'Consumption'
    configuration: union({
      triggerType: worker ? 'Event' : 'Schedule'
      replicaTimeout: worker ? 900 : 300
      replicaRetryLimit: 0
      secrets: [
        { name: 'db', value: database }
        { name: 'pull', value: registryToken }
      ]
      registries: [{ server: 'ghcr.io', username: config.registryUser, passwordSecretRef: 'pull' }]
    }, worker ? event : scheduled)
    template: {
      containers: [{
        name: role
        image: config.image
        command: ['python', '-m', worker ? 'app.jobs.worker' : 'app.jobs.reconcile']
        resources: { cpu: worker ? json('2.0') : json('0.25'), memory: worker ? '4Gi' : '0.5Gi' }
        env: concat(config.controls, [
          { name: 'PROCESS_ROLE', value: role }
          { name: 'DATABASE_URL', secretRef: 'db' }
          { name: 'AUTO_MIGRATE', value: 'false' }
          { name: 'AZURE_ACCOUNT', value: config.account }
          { name: 'AZURE_CLIENT_ID', value: managed.clientId }
          { name: 'STORAGE_BACKEND', value: 'azure' }
          { name: 'QUEUE_BACKEND', value: 'azure' }
          { name: 'TELEMETRY', value: 'true' }
        ])
      }]
    }
  }
}
