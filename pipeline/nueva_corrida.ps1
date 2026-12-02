# Deja los tópicos vacíos para una corrida limpia (borra y recrea 'caras' y 'decisiones').
Set-Location $PSScriptRoot
foreach ($t in 'caras','decisiones') {
  docker exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --delete --topic $t 2>$null
}
Start-Sleep -Seconds 5
docker compose run --rm -T topicos
