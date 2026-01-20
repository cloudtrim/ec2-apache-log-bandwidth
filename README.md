# ec2-apache-log-bandwidth
Automated per-website bandwidth reporting solution using AWS Lambda and Systems Manager. Parses Apache access logs on EC2 to calculate last-24-hours and month-to-date outbound traffic per domain, and sends scheduled email reports via Amazon SES — without SSH or credentials.
