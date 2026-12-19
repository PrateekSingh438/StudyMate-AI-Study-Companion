param name string
param location string
param tags object
resource environment 'Microsoft.App/managedEnvironments@2026-07-01' = {
  name: name
  location: location
  tags: tags
  properties: {
    // Express also reports a Consumption profile but cannot run jobs.
    environmentMode: 'WorkloadProfiles'
    workloadProfiles: [
      { name: 'Consumption', workloadProfileType: 'Consumption' }
    ]
  }
}
output id string = environment.id
output domain string = environment.properties.defaultDomain
