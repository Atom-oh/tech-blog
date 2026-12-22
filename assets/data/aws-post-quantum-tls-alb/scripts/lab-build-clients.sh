R=public.ecr.aws/docker/library
mkdir -p /opt/lab/b && cd /opt/lab/b
b(){ n=$1; mkdir -p $n; cat > $n/Dockerfile; docker build -q -t $n $n >$n/log 2>&1 && echo ok $n || { echo FAIL $n; tail -15 $n/log; }; }
b deb12 <<D &
FROM $R/debian:12
RUN apt-get update -qq && apt-get install -qq -y curl openssl openssh-client ca-certificates
D
b deb13 <<D &
FROM $R/debian:13
RUN apt-get update -qq && apt-get install -qq -y curl openssl openssh-client ca-certificates
D
b ub24 <<D &
FROM $R/ubuntu:24.04
RUN apt-get update -qq && apt-get install -qq -y curl openssl openssh-client ca-certificates
D
b py-old <<D &
FROM $R/python:3.13-slim-bookworm
RUN pip install -q boto3
D
b py-new <<D &
FROM $R/python:3.13-slim-trixie
RUN pip install -q boto3
D
b shark <<D &
FROM $R/alpine:3.22
RUN apk add -q tshark
D
mkdir -p goc java; cat > goc/main.go <<'G'
package main
import ("crypto/tls";"fmt";"net/http";"os";"runtime")
func main(){ c:=&http.Client{Transport:&http.Transport{TLSClientConfig:&tls.Config{InsecureSkipVerify:true}}}
 q,_:=http.NewRequest("GET",os.Args[1],nil); q.Header.Set("User-Agent",runtime.Version()); r,e:=c.Do(q); if e!=nil{panic(e)}; fmt.Println(runtime.Version(),r.Status) }
G
printf 'module x\ngo 1.23\n' > goc/go.mod
for v in 1.23 1.25; do docker run --rm -v $PWD/goc:/s -w /s -e GOFLAGS=-buildvcs=false -e GOTOOLCHAIN=local $R/golang:$v-alpine go build -o go$v . && echo ok go$v; done &
mkdir -p java/src/main/java; cat > java/pom.xml <<'X'
<project xmlns="http://maven.apache.org/POM/4.0.0"><modelVersion>4.0.0</modelVersion><groupId>x</groupId><artifactId>x</artifactId><version>1</version>
<properties><maven.compiler.release>21</maven.compiler.release></properties>
<dependencies>
<dependency><groupId>software.amazon.awssdk</groupId><artifactId>s3</artifactId><version>SDKV</version></dependency>
<dependency><groupId>software.amazon.awssdk</groupId><artifactId>kms</artifactId><version>SDKV</version></dependency>
<dependency><groupId>software.amazon.awssdk</groupId><artifactId>aws-crt-client</artifactId><version>SDKV</version></dependency>
<dependency><groupId>org.slf4j</groupId><artifactId>slf4j-nop</artifactId><version>2.0.16</version></dependency>
</dependencies></project>
X
cat > java/src/main/java/L.java <<'J'
import software.amazon.awssdk.regions.Region; import software.amazon.awssdk.http.*;
import software.amazon.awssdk.http.crt.AwsCrtHttpClient; import software.amazon.awssdk.http.apache.ApacheHttpClient;
import software.amazon.awssdk.services.s3.S3Client; import software.amazon.awssdk.services.kms.KmsClient;
import software.amazon.awssdk.core.client.config.*;
public class L { public static void main(String[] a){
  SdkHttpClient h = switch(a[0]){ case "crt" -> AwsCrtHttpClient.builder().build();
    case "crt-true" -> AwsCrtHttpClient.builder().postQuantumTlsEnabled(true).build();
    case "crt-false" -> AwsCrtHttpClient.builder().postQuantumTlsEnabled(false).build();
    default -> ApacheHttpClient.create(); };
  var o = ClientOverrideConfiguration.builder().putAdvancedOption(SdkAdvancedClientOption.USER_AGENT_SUFFIX, "lab-"+a[1]).build();
  try(var s=S3Client.builder().region(Region.AP_NORTHEAST_2).httpClient(h).overrideConfiguration(o).build()){ s.listBuckets(); }
  SdkHttpClient h2 = switch(a[0]){ case "crt" -> AwsCrtHttpClient.builder().build();
    case "crt-true" -> AwsCrtHttpClient.builder().postQuantumTlsEnabled(true).build();
    case "crt-false" -> AwsCrtHttpClient.builder().postQuantumTlsEnabled(false).build();
    default -> ApacheHttpClient.create(); };
  try(var k=KmsClient.builder().region(Region.AP_NORTHEAST_2).httpClient(h2).overrideConfiguration(o).build()){ k.listKeys(); }
  System.out.println("java "+System.getProperty("java.version")+" sdk "+software.amazon.awssdk.core.util.VersionInfo.SDK_VERSION+" "+a[0]); } }
J
V=$(curl -s https://repo1.maven.org/maven2/software/amazon/awssdk/bom/maven-metadata.xml | grep -o '<release>[^<]*' | cut -d'>' -f2); echo latest-sdk $V
for v in new:$V old:2.35.10; do n=${v%%:*}; mkdir -p java-$n; cp -r java/* java-$n/; sed -i "s/SDKV/${v#*:}/" java-$n/pom.xml; docker run --rm -v $PWD/java-$n:/p -w /p $R/maven:3-eclipse-temurin-21 mvn -q -B package dependency:copy-dependencies -DoutputDirectory=lib >java-$n/log 2>&1 && echo ok java-$n || tail -5 java-$n/log; done &
(docker pull -q $R/eclipse-temurin:27-jdk 2>&1 || docker pull -q $R/openjdk:27-slim 2>&1) | tail -1 &
wait; docker images --format '{{.Repository}}:{{.Tag}}' | sort
