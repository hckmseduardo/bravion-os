<div align="center">

<img src="branding/bravion-os.png" width="112" alt="Símbolo do Bravion OS">

# Bravion OS

### Linux para desenvolvedores que constroem com IA.

**Linux From Scratch · COSMIC / Wayland · Store em Rust**

[English](README.md) · [Como gerar](docs/building.md) · [Instalação](docs/installation.md) · [Validação](docs/validation.md)

</div>

![Wallpaper original do Bravion](branding/bravion-wallpaper.png)

O Bravion reúne terminal, editor, navegador e ferramentas de IA em um ambiente voltado ao desenvolvimento, à automação e à robótica. A base Linux e o desktop são construídos a partir das fontes; Rust e Node.js usam distribuições binárias oficiais verificadas; os builds atuais instalam o Brave pelo Flathub, com metadados assinados. O projeto ainda é experimental: não inclui ROS nem garantias de tempo real.

## O que vem na imagem

- Desktop **COSMIC com Wayland**, Workspaces, terminal, arquivos e COSMIC Edit.
- **Bravion Store em Rust**, com cartões de aplicativos, filtros, instalação, progresso, abertura e mensagens de erro.
- **Git, Rust, Node.js e npm** para desenvolvimento.
- **Brave pré-instalado como Flatpak**, incluindo o runtime, nos próximos builds.
- **Flathub e o repositório oficial do COSMIC** configurados para a COSMIC Store.
- **PipeWire e WirePlumber** para áudio e microfone.
- **NetworkManager** para Ethernet e Wi-Fi, mais **OpenSSH**.
- Assistente inicial para criar sua conta e configurar a rede, sem senha padrão.

A Store oferece ferramentas como Codex, Claude Code, Grok Build e VS Code, além de clientes desktop opcionais conforme a disponibilidade dos fornecedores. A instalação não inclui contas, assinaturas ou créditos de API.

Os próximos builds também configuram o repositório Flatpak oficial e assinado do Amazing Chat na COSMIC Store e oferecem o aplicativo na Bravion Store. As duas lojas usam o mesmo pacote e reconhecem a mesma instalação. Veja o [guia do Amazing Chat](docs/amazing-chat.md), incluindo instalação em imagens existentes e atualizações.

## Plataformas

| Destino | Arquitetura | Situação |
| --- | --- | --- |
| Raspberry Pi 4 por USB | ARM64 | Build nativo e boot do kernel no QEMU aprovados; teste físico no Pi pendente |
| Parallels no Apple Silicon | ARM64 | Edição UEFI genérica em PVM; boot por firmware e conversão de disco aprovados; sessão gráfica no M4 não testada |
| PCs Intel e AMD de 64 bits | x86-64 / AMD64 | Imagem inicializável experimental; build nativo e boot UEFI no QEMU aprovados; PCs físicos não testados |
| UTM no Apple Silicon | ARM64 | Ambiente histórico de desenvolvimento; revisão atual não validada |
| Docker | AMD64 e ARM64 | Edições nativas de terminal com testes reais de ferramentas, rede, persistência, sinais e carga do arquivo |
| WSL2 | AMD64 | Rootfs importável; publicação exige importação, conta, systemd, sudo e ferramentas no Windows real; ARM64 desativado sem host de validação |

**AMD64 e x86-64 são nomes da mesma arquitetura de 64 bits para Intel e AMD. ARM64 é outra arquitetura.** As imagens do Pi e do Parallels têm requisitos de boot diferentes.

## Geração automática

Com Python 3 e Docker instalados:

```sh
git clone https://github.com/hckmseduardo/bravion-os.git
cd bravion-os
./bravion check
./bravion build --target pi4-arm64 --storage /caminho/absoluto/build-pi4
```

Outros destinos:

```sh
./bravion build --target parallels-arm64 --storage /caminho/absoluto/build-parallels
./bravion build --target amd64 --storage /caminho/absoluto/build-amd64
```

Um comando prepara o ambiente isolado, baixa e verifica fontes, compila o sistema e o desktop, aplica os ajustes, gera a imagem, compacta e executa verificações de integridade e boot. Não é necessário compilar pacotes ou montar imagens manualmente.

Use um diretório exclusivo por arquitetura e revisão de fontes, com **pelo menos 80 GiB livres**. Prefira SSD e 8–16 GiB de RAM no Docker. A compilação emulada de AMD64 em um Mac ARM pode demorar bastante. `--jobs 1` reduz a pressão de memória.

A variante Parallels gerada diretamente pela CLI encontra o ISO oficial ARM64 dos Tools na instalação local do Mac; em outro ambiente, informe `--tools-iso /caminho/prl-tools-lin-arm.iso`. Esse componente proprietário não está no repositório. A edição UEFI genérica do pipeline diário não inclui nem exige Tools.

```sh
./bravion status --storage /caminho/absoluto/build-pi4
```

Os resultados ficam em `<storage>/outputs`. Repetir o mesmo comando retoma etapas concluídas. Correções restritas a etapas ainda não iniciadas podem ser retomadas automaticamente, após comparar os dados de entrada. Mudanças que afetem etapas já iniciadas exigem outro diretório.

As compilações nativas AMD64 e Pi 4 a partir das fontes, com retomadas protegidas, concluíram a geração e os testes de boot. As novas edições têm validação independente por destino; login gráfico no M4 e hardware físico continuam fora dessa cobertura. Consulte o [registro de validação](docs/validation.md), incluindo a limitação do Rust na imagem PC anterior.

## Edição de terminal para Docker

Use os [releases diários Docker AMD64 e ARM64](https://github.com/hckmseduardo/bravion-os/releases), que substituem a prévia manual de 3 de dezembro para novos downloads. As duas arquiteturas têm testes reais de ferramentas, compilação C/Rust, Python SSL/sqlite, HTTPS/Git, instalação npm pelo usuário, volumes persistentes, sinais e carga do arquivo. As edições usam o mesmo Linux From Scratch e incluem Bash, GCC, Python, Git, curl, Rust/Cargo e Node.js/npm. O contêiner usa o kernel do Docker e inicia como usuário `bravion`, sem privilégios; COSMIC e a Store gráfica ficam nas edições para VM e hardware.

```sh
# Depois de baixar o release AMD64 e seu arquivo de checksum:
sha256sum -c bravion-os-0.12.0-dev-docker-amd64.tar.gz.sha256
docker load --input bravion-os-0.12.0-dev-docker-amd64.tar.gz
docker run --rm -it --init \
  --mount type=volume,src=bravion-home,dst=/home/bravion \
  --mount type=volume,src=bravion-projects,dst=/workspace \
  bravion-os:0.12.0-dev-amd64
```

A imagem pronta funciona sem modo privilegiado. No ARM64, use o arquivo `docker-arm64` e a tag `bravion-os:0.12.0-dev-arm64`. A compilação nova a partir das fontes exige Docker privilegiado e 80 GiB livres. Não há imagem pré-compilada publicada em registry. Consulte o [guia Docker](docs/containers.md) para volumes e o [guia das edições diárias](docs/editions.md) para verificações e importação no Parallels e no WSL2.

## Imagens ARM64 e tamanhos

- [Parallels ARM64 UEFI](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-parallels-arm64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883)
- [Docker AMD64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-docker-amd64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883)
- [Docker ARM64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-docker-arm64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883)
- [WSL2 AMD64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-wsl2-amd64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883)

Os [releases de desenvolvimento](https://github.com/hckmseduardo/bravion-os/releases) contêm os arquivos publicados, checksums, relatórios e instruções de uso. Downloads grandes são divididos em partes; siga `REASSEMBLE.txt` antes de importar. Os tamanhos variam por edição. As imagens locais históricas 0.11.1 tiveram aproximadamente 1,06 GB no Pi e 1,63 GB no Parallels; não são referência para o tamanho atual.

A imagem compactada representa o conteúdo; a capacidade disponível no disco virtual pode ser maior. No Pi, use **Raspberry Pi Imager → Use custom**. No Parallels, extraia o ZIP e abra o `.pvm`. Veja o [guia de instalação](docs/installation.md).

## Monitores e mouse

O Bravion corrige o mapeamento absoluto do dispositivo **Parallels Virtual Mouse** para toda a área do desktop estendido, preservando o mapeamento dos demais dispositivos. O cliente gráfico dos Tools, incompatível com a configuração COSMIC observada, fica desativado; o daemon dos Tools permanece separado. O Workspaces usa screencopy em memória compartilhada para evitar a falha observada com VirtIO/DMA-BUF.

## Participar

Ajude com builds limpos, instalações novas, suporte de hardware, áudio, Wi-Fi e testes AMD64. Consulte [CONTRIBUTING.md](CONTRIBUTING.md) e informe sempre o que foi realmente testado.

O trabalho original do Bravion usa [MIT](LICENSE), com exceções e componentes de terceiros descritos em [THIRD_PARTY.md](THIRD_PARTY.md). As modificações derivadas do COSMIC preservam GPL-3.0-only; kernel, firmware e aplicativos mantêm suas próprias condições. A arte Bravion é original e não contém personagens de franquias.

### Navegador e fontes de aplicativos

A geração instala o Brave para todos os usuários antes de empacotar a imagem; o primeiro login não precisa baixar o navegador. A versão 0.11.1 já gerada ainda contém o navegador nativo. Os novos builds usam Flatpak e mantêm o lançador Wayland com o ajuste de renderização para a VM.

Os descritores assinados do Flathub e do COSMIC acompanham o código. As fontes do usuário são inicializadas na sessão gráfica para permitir a descoberta de applets do COSMIC. Os aplicativos oferecidos pelos repositórios dependem da arquitetura e da disponibilidade de cada mantenedor.

O Brave e seu runtime seguem as versões disponíveis no Flathub no momento da configuração. Os commits instalados ficam registrados em `/usr/share/bravion/flatpak-build.txt`; builds feitos em datas diferentes podem conter versões diferentes. A geração automática não implica reprodutibilidade byte a byte.
