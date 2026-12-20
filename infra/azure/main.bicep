targetScope = 'resourceGroup'

// Synthetic staging only. Use a dedicated empty resource group.
param location string = 'eastasia'
@minLength(3)
@maxLength(12)
param prefix string = 'sm-stage'
@description('Reviewed GHCR digest, ghcr.io/owner/name@sha256:...')
param image string
param registryUser string
@secure()
param registryToken string
@secure()
param apiDatabase string
@secure()
param workerDatabase string
@secure()
param repairDatabase string
@secure()
param signingKey string
@secure()
param openrouterApiKey string = ''
@secure()
param groqApiKey string = ''
param frontendOrigin string
param extraOrigins string = ''
param googleClientId string = ''
@secure()
param googleClientSecret string = ''
@secure()
@description('Master keys for users\' own API keys. See api.bicep.')
param providerKeySecrets string = ''
@description('Single allowed CIDR, or empty for public ingress.')
param testerCidr string = ''
@secure()
param alertEmail string
@description('First day of current UTC month, ISO 8601')
param budgetStart string

// Supply conservative rounded-up meters at each supervised staging window.
@minValue(0)
param combinedHours int = 0
@minValue(0)
param forecastUsd int = 0
@minValue(0)
param termSpendUsd int = 0
param suspended bool = false

var tags = { application: 'StudyMate', environment: 'synthetic-staging', budget: 'student' }
var roles = ['api', 'worker', 'repair', 'scaler']

module identity 'identity.bicep' = [for role in roles: {
  name: '${prefix}-identity-${role}'
  params: {
    name: '${prefix}-${role}'
    location: location
    tags: tags
  }
}]

module environment 'environment.bicep' = {
  name: '${prefix}-environment'
  params: {
    name: '${prefix}-env'
    location: location
    tags: tags
  }
}

module storage 'storage.bicep' = {
  name: '${prefix}-storage'
  params: {
    name: 'smstg${uniqueString(resourceGroup().id, prefix)}'
    location: location
    tags: tags
    principals: [for (role, i) in roles: identity[i].outputs.principal]
  }
}

module budget 'budget.bicep' = {
  name: '${prefix}-budget'
  params: {
    prefix: prefix
    alertEmail: alertEmail
    start: budgetStart
  }
}

var common = {
  environment: environment.outputs.id
  domain: environment.outputs.domain
  location: location
  tags: tags
  image: image
  registryUser: registryUser
  account: storage.outputs.account
  controls: [
    { name: 'COMBINED_HOURS', value: string(combinedHours) }
    { name: 'FORECAST_USD', value: string(forecastUsd) }
    { name: 'TERM_SPEND_USD', value: string(termSpendUsd) }
    { name: 'SUSPENDED', value: string(suspended) }
    { name: 'VERIFIED_GRANTS', value: 'false' }
    { name: 'MAX_STORAGE_BYTES', value: '1000000000' }
  ]
}

module api 'api.bicep' = {
  name: '${prefix}-api'
  params: {
    name: '${prefix}-api'
    config: common
    managed: identity[0].outputs.managed
    database: apiDatabase
    signingKey: signingKey
    registryToken: registryToken
    frontendOrigin: frontendOrigin
    testerCidr: testerCidr
    openrouterApiKey: openrouterApiKey
    groqApiKey: groqApiKey
    extraOrigins: extraOrigins
    googleClientId: googleClientId
    googleClientSecret: googleClientSecret
    providerKeySecrets: providerKeySecrets
  }
  dependsOn: [budget]
}

module jobs 'job.bicep' = [for (role, i) in ['worker', 'repair']: {
  name: '${prefix}-${role}'
  params: {
    name: '${prefix}-${role}'
    role: role
    config: common
    managed: identity[i+1].outputs.managed
    scaler: identity[3].outputs.managed.id
    database: i == 0 ? workerDatabase : repairDatabase
    registryToken: registryToken
  }
  dependsOn: [budget]
}]
