param name string
param location string
param tags object
resource owner 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: name
  location: location
  tags: tags
}

output principal string = owner.properties.principalId
output managed object = { id: owner.id, clientId: owner.properties.clientId }
