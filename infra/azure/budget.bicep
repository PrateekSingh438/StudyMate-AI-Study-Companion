param prefix string
param start string
@description('Monthly alert amount in the subscription billing currency. This staging account reports INR.')
@minValue(1)
param monthlyAlertAmount int = 400
@secure()
param alertEmail string

var notices = [for i in range(0, 6): {
  name: '${i < 3 ? 'actual' : 'forecast'}${i}'
  properties: {
    enabled: true
    operator: 'GreaterThanOrEqualTo'
    thresholdType: i < 3 ? 'Actual' : 'Forecasted'
    threshold: [50, 80, 100][i % 3]
    contactEmails: [alertEmail]
  }
}]

resource monthly 'Microsoft.Consumption/budgets@2023-05-01' = {
  name: '${prefix}-monthly'
  properties: {
    category: 'Cost'
    amount: monthlyAlertAmount
    timeGrain: 'Monthly'
    timePeriod: { startDate: start }
    notifications: toObject(notices, x => x.name, x => x.properties)
  }
}
