param name string
param location string
param tags object
param principals array

resource account 'Microsoft.Storage/storageAccounts@2025-01-01' = {
  name: name
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    accessTier: 'Hot'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    supportsHttpsTrafficOnly: true
    minimumTlsVersion: 'TLS1_2'
    allowCrossTenantReplication: false
  }
}
resource blob 'Microsoft.Storage/storageAccounts/blobServices@2025-01-01' = {
  name: 'default'
  parent: account
  properties: {
    isVersioningEnabled: false
    deleteRetentionPolicy: { enabled: false }
  }
}
resource originals 'Microsoft.Storage/storageAccounts/blobServices/containers@2025-01-01' = {
  parent: blob
  name: 'originals'
  properties: { publicAccess: 'None' }
}
resource queues 'Microsoft.Storage/storageAccounts/queueServices@2025-01-01' = {
  name: 'default'
  parent: account
  properties: {}
}
resource ingest 'Microsoft.Storage/storageAccounts/queueServices/queues@2025-01-01' = {
  parent: queues
  name: 'ingest'
  properties: {}
}

var objects = 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs'
var queue = 'Microsoft.Storage/storageAccounts/queueServices/queues'
var messages = '${queue}/messages'
// Avoid account-wide built-ins. Update Message requires write in addition to process.
var permissions = [
  { role: 'create-read', data: ['${objects}/read', '${objects}/add/action'] }
  { role: 'read', data: ['${objects}/read'] }
  { role: 'purge', data: ['${objects}/delete'] }
  { role: 'notify', data: ['${messages}/add/action'] }
  { role: 'consume', data: ['${messages}/process/action', '${messages}/write'] }
  { role: 'depth', data: [] }
]
resource definitions 'Microsoft.Authorization/roleDefinitions@2022-04-01' = [for p in permissions: {
  name: guid(resourceGroup().id, name, p.role)
  properties: {
    roleName: '${name}-${p.role}'
    type: 'CustomRole'
    assignableScopes: [resourceGroup().id]
    permissions: [{
      actions: p.role == 'depth' ? ['${queue}/read'] : []
      dataActions: p.data
    }]
  }
}]

resource objectGrants 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for i in range(0, 3): {
  name: guid(originals.id, principals[i], definitions[i].id)
  scope: originals
  properties: {
    principalType: 'ServicePrincipal'
    principalId: principals[i]
    roleDefinitionId: definitions[i].id
  }
}]
resource messageGrants 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (index, i) in [3, 4, 3, 5]: {
  name: guid(ingest.id, principals[i], definitions[index].id)
  scope: ingest
  properties: {
    principalType: 'ServicePrincipal'
    principalId: principals[i]
    roleDefinitionId: definitions[index].id
  }
}]
output account string = account.name
