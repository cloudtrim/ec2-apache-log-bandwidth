# ec2-apache-log-bandwidth
Automated per-website bandwidth reporting solution using AWS Lambda and Systems Manager. Parses Apache access logs on EC2 to calculate last-24-hours and month-to-date outbound traffic per domain, and sends scheduled email reports via Amazon SES without SSH or stored credentials.

## Overview
This project provides a production-ready AWS Lambda function that executes an SSM Run Command on a single EC2 instance hosting multiple websites (Virtualmin). The command parses Apache access logs in `/var/log/virtualmin/` and reports per-domain outbound traffic for:
- Last 24 hours (UTC)
- Month to date (UTC)

## Key Requirements (Implemented)
- Lambda runtime: Python 3.12
- Uses `boto3` with `ssm.send_command` and `ssm.get_command_invocation`
- SSM Run Command parses both current and rotated `.gz` logs
- Ignores `bytes = "-"` lines
- Outputs `domain|LAST24_MB|MTD_MB`
- Sends a formatted report via Amazon SES
- No SSH, no credentials in code

## Lambda Source Code
See `lambda_function.py`.

## Embedded SSM Script
See `ssm_script.sh` for the standalone script version. The same script is embedded into `lambda_function.py` as `SSM_SCRIPT`.

## SSM Script Output Format
```
domain|LAST24_MB|MTD_MB
cloudtrim.in|132.42|2934.77
wildgreens.cloudtrim.in|54.21|1189.03
```

## IAM Policy: Lambda Execution Role
See `iam/lambda_policy.json`.

## IAM Policy: EC2 Instance Role (SSM)
See `iam/ec2_ssm_policy.json`.

## Deployment Instructions
1) IAM setup:
   - Create a Lambda execution role with the Lambda policy above and basic logging.
   - Attach `AmazonSSMManagedInstanceCore` to the EC2 instance role (or use the policy above).
2) Lambda environment variables:
   - `INSTANCE_ID`
   - `REGION`
   - `SES_FROM_EMAIL`
   - `SES_TO_EMAIL`
3) SES verification:
   - Verify `SES_FROM_EMAIL` (and `SES_TO_EMAIL` if SES is still in sandbox).
   - Move SES out of sandbox for production sending.
4) Scheduling:
   - Use EventBridge to invoke Lambda daily.

## Optional (Not Implemented)
- DynamoDB storage for historical data
- Dashboard integration
- Per-hour granularity
- Threshold alerts
- Monthly CSV export
his 
