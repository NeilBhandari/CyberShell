FROM eclipse-temurin:21-jdk-jammy
WORKDIR /app
COPY Check.java /app/
RUN javac -proc:none Check.java
USER 65534:65534
WORKDIR /tmp
ENTRYPOINT ["sh","-c","mkdir src classes && cd src && tar -xf - && exec timeout 65 java -XX:ActiveProcessorCount=1 -Xmx360m -XX:-UsePerfData -cp /app Check ../classes"]
