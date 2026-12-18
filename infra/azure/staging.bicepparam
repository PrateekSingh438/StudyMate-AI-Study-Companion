using './main.bicep'
param location = 'centralindia'
param prefix = 'sm-stage'
param testerCidr = readEnvironmentVariable('STAGE_TESTER_CIDR')
param image = readEnvironmentVariable('STAGE_IMAGE_DIGEST')
param frontendOrigin = readEnvironmentVariable('STAGE_FRONTEND_ORIGIN')
param registryUser = readEnvironmentVariable('STAGE_REGISTRY_USER')
param registryToken = readEnvironmentVariable('STAGE_REGISTRY_TOKEN')
param apiDatabase = readEnvironmentVariable('STAGE_API_DATABASE')
param workerDatabase = readEnvironmentVariable('STAGE_WORKER_DATABASE')
param repairDatabase = readEnvironmentVariable('STAGE_REPAIR_DATABASE')
param signingKey = readEnvironmentVariable('STAGE_SIGNING_KEY')
param alertEmail = readEnvironmentVariable('STAGE_ALERT_EMAIL')
param budgetStart = readEnvironmentVariable('STAGE_BUDGET_START')
