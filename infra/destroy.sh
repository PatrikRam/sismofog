#!/usr/bin/env bash
# Destrucción limpia de SismoFog en AWS.
#
#   ./infra/destroy.sh          -> borra la capa serverless (infra/terraform)
#   ./infra/destroy.sh --todo   -> además borra el bootstrap (rol OIDC,
#                                  presupuesto y bucket del estado)
#
# Requiere credenciales de AWS de la cuenta (perfil por defecto o AWS_PROFILE).
set -euo pipefail

REGION="${AWS_REGION:-us-east-2}"
RAIZ="$(cd "$(dirname "$0")" && pwd)"
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
BUCKET="sismofog-tfstate-${CUENTA}"

echo ">> Cuenta ${CUENTA}, región ${REGION}"

echo ">> 1/3 terraform destroy de la capa serverless"
cd "${RAIZ}/terraform"
terraform init -input=false -reconfigure \
  -backend-config="bucket=${BUCKET}" -backend-config="region=${REGION}" >/dev/null
aws s3 cp "s3://${BUCKET}/config/terraform.tfvars" terraform.tfvars >/dev/null 2>&1 || true
terraform destroy -input=false -auto-approve

echo ">> 2/3 Verificando que no quedó nada con prefijo sismofog"
quedan=0
aws lambda list-functions --region "$REGION" --query "Functions[?starts_with(FunctionName,'sismofog-')].FunctionName" --output text | grep . && quedan=1
aws dynamodb list-tables --region "$REGION" --query "TableNames[?starts_with(@,'sismofog-')]" --output text | grep . && quedan=1
aws apigatewayv2 get-apis --region "$REGION" --query "Items[?starts_with(Name,'sismofog-')].Name" --output text | grep . && quedan=1
aws scheduler list-schedules --region "$REGION" --name-prefix sismofog- --query "Schedules[].Name" --output text | grep . && quedan=1
aws logs describe-log-groups --region "$REGION" --log-group-name-prefix /aws/lambda/sismofog- --query "logGroups[].logGroupName" --output text | grep . && quedan=1
if [ "$quedan" = 1 ]; then
  echo "!! Quedaron recursos (arriba). Revísalos antes de seguir." >&2
  exit 1
fi
echo "   Nada pendiente."

if [ "${1:-}" != "--todo" ]; then
  echo ">> Listo. El bootstrap (rol OIDC, presupuesto, bucket de estado) sigue en pie."
  exit 0
fi

echo ">> 3/3 terraform destroy del bootstrap"
cd "${RAIZ}/bootstrap"
terraform init -input=false >/dev/null
terraform destroy -input=false -auto-approve
echo ">> Cuenta limpia."
