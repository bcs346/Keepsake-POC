// Keepsakes COS AI pilot: data-prep infrastructure (rg-keepsakes-cos-poc).
// Deploy: az deployment group create -g rg-keepsakes-cos-poc -f infra\main.bicep -p infra\main.parameters.json
// Pre-existing: fdry-keepsakes-cos-poc (+ project), appi-keepsakes-cos-poc, kv-keepsakes-cos-poc.

param location string = 'centralus'
@description('Content Understanding is not offered in Central US.')
param cuLocation string = 'southcentralus'
param clientIp string
param sqlAdminObjectId string
param sqlAdminLogin string
@description('Requires Microsoft.Sql to be registered on the subscription (Owner action).')
param deploySql bool = false
param budgetEmails array
param budgetStartDate string = '2026-11-01'
@description('Entra-only: storage shared key off, Search keys off, CU Foundry local auth off.')
param keyless bool = true
@description('Claim-tier SQL MCP Server (Data API builder) on Container Apps.')
param deployDab bool = true

var tags = {
  project: 'keepsakes-cos-pilot'
  workstream: 'data-prep'
  teardown: '2026-12-31'
}

// ---------- Storage: raw snapshot (WORM), prepped docs, thumbnails, curated extracts, eval ----------
resource st 'Microsoft.Storage/storageAccounts@2024-01-01' = {
  name: 'stkeepsakescospoc'
  location: location
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  tags: tags
  properties: {
    accessTier: 'Hot'
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    // Entra only once everything runs on managed identity (11/20)
    allowSharedKeyAccess: !keyless
    supportsHttpsTrafficOnly: true
    publicNetworkAccess: 'Enabled'
    networkAcls: { defaultAction: 'Allow', bypass: 'AzureServices' }
  }
}

resource blobSvc 'Microsoft.Storage/storageAccounts/blobServices@2024-01-01' = {
  parent: st
  name: 'default'
  properties: {
    deleteRetentionPolicy: { enabled: true, days: 14 }
    containerDeleteRetentionPolicy: { enabled: true, days: 14 }
  }
}

var containerNames = ['raw', 'kb-docs', 'thumbs', 'curated', 'eval']
resource containers 'Microsoft.Storage/storageAccounts/blobServices/containers@2024-01-01' = [for c in containerNames: {
  parent: blobSvc
  name: c
  properties: { publicAccess: 'None' }
}]

// Unlocked WORM on the raw snapshot: blobs can't be changed or deleted for 42 days (to 12/31).
// Unlocked so the policy can be removed for teardown.
resource rawWorm 'Microsoft.Storage/storageAccounts/blobServices/containers/immutabilityPolicies@2024-01-01' = {
  parent: containers[0]
  name: 'default'
  properties: {
    immutabilityPeriodSinceCreationInDays: 42
    allowProtectedAppendWrites: false
  }
}

// ---------- Foundry (South Central US) for Content Understanding + embeddings + figure verbalization ----------
resource cu 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: 'fdry-keepsakes-cu-scus'
  location: cuLocation
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  tags: tags
  properties: {
    customSubDomainName: 'fdry-keepsakes-cu-scus'
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: keyless
  }
}

resource cuEmbed 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: cu
  name: 'text-embedding-3-large'
  sku: { name: 'GlobalStandard', capacity: 1000 }  // 1M TPM: CU figure verbalization runs in parallel (429s at 150K)
  properties: {
    model: { format: 'OpenAI', name: 'text-embedding-3-large', version: '1' }
  }
}

resource cuChat 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: cu
  name: 'gpt-6.1-sol'
  sku: { name: 'GlobalStandard', capacity: 1000 }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-6.1-sol', version: '2026-09-29' }
  }
  dependsOn: [cuEmbed]
}

// ---------- Existing Foundry (Central US): photo attributes + light retrieval tests ----------
resource fdry 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: 'fdry-keepsakes-cos-poc'
}

resource astra 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: fdry
  name: 'gpt-6.2-astra'
  sku: { name: 'GlobalStandard', capacity: 150 }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-6.2-astra', version: '2026-11-17' }
  }
}

resource sol 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: fdry
  name: 'gpt-6.2-sol'
  sku: { name: 'GlobalStandard', capacity: 150 }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-6.2-sol', version: '2026-11-17' }
  }
  dependsOn: [astra]
}

// Test agent / KB-compatible model on the project resource (Agent Service returned empty output for gpt-6.2-* on 11/19)
resource sol61 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: fdry
  name: 'gpt-6.1-sol'
  sku: { name: 'GlobalStandard', capacity: 150 }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-6.1-sol', version: '2026-09-29' }
  }
  dependsOn: [sol]
}

// ---------- Foundry IQ (AI Search) Serverless ----------
resource srch 'Microsoft.Search/searchServices@2026-09-01-preview' = {
  name: 'srch-keepsakes-cos-poc'
  location: location
  sku: { name: 'serverless' }
  identity: { type: 'SystemAssigned' }
  tags: tags
  properties: {
    publicNetworkAccess: 'Enabled'
    // Entra only: no admin/query keys (knowledge source, KB and Foundry connection all use managed identity)
    disableLocalAuth: keyless
    authOptions: keyless ? null : { aadOrApiKey: { aadAuthFailureMode: 'http401WithBearerChallenge' } }
    // free plan caps at 1,000 semantic requests/month; standard is pay-per-use after that
    semanticSearch: 'standard'
  }
}

// ---------- Identity the agents run as (ACA apps/jobs). Read-only data roles: infra\scripts\rbac_assign.py ----------
resource agentsId 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-keepsakes-agents'
  location: location
  tags: tags
}

resource dabId 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-keepsakes-dab'
  location: location
  tags: tags
}

// ---------- Log Analytics + Container Apps environment (DAB SQL MCP, ETL job) ----------
resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-keepsakes-cos-poc'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: json('0.5') }
  }
}

resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-keepsakes-cos-poc'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: law.properties.customerId
        sharedKey: law.listKeys().primarySharedKey
      }
    }
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
  }
}

// ---------- Claim tier: SQL MCP Server (Data API builder 2.0) over the six governed views ----------
// Config is generated from the data dictionary (dataprep\dab\build_dab_config.py) and mounted from a secret, so no registry
// is needed. DAB signs in to SQL as id-keepsakes-dab (contained user in keepsakes_reader: SELECT on views only).
resource dab 'Microsoft.App/containerApps@2024-03-01' = if (deployDab) {
  name: 'ca-keepsakes-dab'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${dabId.id}': {} } }
  properties: {
    environmentId: cae.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      secrets: [ { name: 'dab-config', value: loadTextContent('../dataprep/dab/dab-config.json') } ]
      // internal only: reachable from apps/jobs in cae-keepsakes-cos-poc (agents), never from the internet
      ingress: {
        external: false
        targetPort: 5000
        transport: 'auto'
        allowInsecure: true
      }
    }
    template: {
      containers: [
        {
          name: 'dab'
          image: 'mcr.microsoft.com/azure-databases/data-api-builder:2.0.8'
          command: [ 'dotnet', 'Azure.DataApiBuilder.Service.dll', '--ConfigFileName', '/mnt/dab/dab-config.json' ]
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            {
              name: 'MSSQL_CONNECTION_STRING'
              value: 'Server=tcp:sql-keepsakes-cos-poc${environment().suffixes.sqlServerHostname},1433;Initial Catalog=sqldb-keepsakes-cos;Authentication=Active Directory Managed Identity;User Id=${dabId.properties.clientId};Encrypt=True;TrustServerCertificate=False;Connection Timeout=90;'
            }
          ]
          volumeMounts: [ { volumeName: 'dabcfg', mountPath: '/mnt/dab' } ]
        }
      ]
      volumes: [ { name: 'dabcfg', storageType: 'Secret', secrets: [ { secretRef: 'dab-config', path: 'dab-config.json' } ] } ]
      scale: { minReplicas: 0, maxReplicas: 1, rules: [ { name: 'http', http: { metadata: { concurrentRequests: '20' } } } ] }
    }
  }
}

// ---------- Azure SQL serverless (free offer); gated on Microsoft.Sql registration ----------
resource sql 'Microsoft.Sql/servers@2023-08-01-preview' = if (deploySql) {
  name: 'sql-keepsakes-cos-poc'
  location: location
  tags: tags
  properties: {
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    administrators: {
      administratorType: 'ActiveDirectory'
      azureADOnlyAuthentication: true
      login: sqlAdminLogin
      sid: sqlAdminObjectId
      tenantId: subscription().tenantId
      principalType: 'User'
    }
  }
}

resource sqlDb 'Microsoft.Sql/servers/databases@2023-08-01-preview' = if (deploySql) {
  parent: sql
  name: 'sqldb-keepsakes-cos'
  location: location
  tags: tags
  sku: { name: 'GP_S_Gen5', tier: 'GeneralPurpose', family: 'Gen5', capacity: 2 }
  properties: {
    useFreeLimit: true
    // Bill past the monthly free vCore-seconds instead of pausing until next month mid-pilot.
    freeLimitExhaustionBehavior: 'BillOverUsage'
    // Pilot testing window: never auto-pause (-1). Back to 60 after 12/18.
    autoPauseDelay: -1
    minCapacity: json('0.5')
    maxSizeBytes: 34359738368
  }
}

resource sqlFwAzure 'Microsoft.Sql/servers/firewallRules@2023-08-01-preview' = if (deploySql) {
  parent: sql
  name: 'AllowAllWindowsAzureIps'
  properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
}

resource sqlFwClient 'Microsoft.Sql/servers/firewallRules@2023-08-01-preview' = if (deploySql) {
  parent: sql
  name: 'admin-client'
  properties: { startIpAddress: clientIp, endIpAddress: clientIp }
}

// SQL auditing -> Log Analytics: every query (incl. agent free-SQL in the explore tier) is logged
resource sqlAudit 'Microsoft.Sql/servers/auditingSettings@2023-08-01-preview' = if (deploySql) {
  parent: sql
  name: 'default'
  properties: {
    state: 'Enabled'
    isAzureMonitorTargetEnabled: true
    auditActionsAndGroups: [
      'BATCH_COMPLETED_GROUP'
      'SUCCESSFUL_DATABASE_AUTHENTICATION_GROUP'
      'FAILED_DATABASE_AUTHENTICATION_GROUP'
    ]
  }
}

resource sqlMaster 'Microsoft.Sql/servers/databases@2023-08-01-preview' existing = if (deploySql) {
  parent: sql
  name: 'master'
}

resource sqlAuditDiag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = if (deploySql) {
  scope: sqlMaster
  name: 'sql-audit-to-law'
  properties: {
    workspaceId: law.id
    logs: [{ category: 'SQLSecurityAuditEvents', enabled: true }]
  }
}

// ---------- Budget guardrail (the app-side cost ledger is the hard stop) ----------
resource budget 'Microsoft.Consumption/budgets@2023-05-01' = {
  name: 'budget-keepsakes-cos-pilot'
  properties: {
    category: 'Cost'
    amount: 1500
    timeGrain: 'Annually'
    timePeriod: { startDate: budgetStartDate, endDate: '2027-01-31' }
    notifications: {
      actual80: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 80
        thresholdType: 'Actual'
        contactEmails: budgetEmails
      }
      forecast100: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 100
        thresholdType: 'Forecasted'
        contactEmails: budgetEmails
      }
    }
  }
}

output storageAccount string = st.name
output searchEndpoint string = 'https://${srch.name}.search.windows.net'
output searchPrincipalId string = srch.identity.principalId
output cuEndpoint string = 'https://${cu.properties.customSubDomainName}.services.ai.azure.com'
output cuPrincipalId string = cu.identity.principalId
output caeId string = cae.id
output agentsIdentityClientId string = agentsId.properties.clientId
output agentsIdentityPrincipalId string = agentsId.properties.principalId
output dabIdentityClientId string = dabId.properties.clientId
output dabUrl string = deployDab ? 'https://${dab.properties.configuration.ingress.fqdn}' : ''




