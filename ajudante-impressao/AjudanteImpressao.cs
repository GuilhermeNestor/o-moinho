// Ajudante de impressão do O Moinho: fica no computador do Gourmet, entre o Gourmet e a impressora térmica.
//
// O instalador cria a impressora "Fechamento O Moinho", que entrega o trabalho nesta porta (só deste computador).
// Para cada trabalho: 1) guarda na fila de impressão; 2) salva a cópia (.prn) para O Moinho ler;
// 3) manda para a impressora de verdade. Se um passo falhar, os outros continuam. O papel vem sempre primeiro:
// sem disco para guardar, imprime direto da memória. Com o ajudante fechado, o Windows segura o trabalho na fila.
// O mesmo programa serve em todos os computadores do caixa (papel= no config.txt): o "principal" (PC 1, com O Moinho)
// também recebe pela rede as cópias dos outros; o "caixa" (PC 2 a PC 9) envia as dele e repete até o PC 1 confirmar.
// Compila com o csc.exe do .NET Framework, que já vem no Windows (C# 5).
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

static class Ajudante
{
    const string Nome = "O Moinho - fechamentos";
    const string Virtual = "Fechamento O Moinho";
    const string Teste = "O MOINHO - TESTE DO AJUDANTE";
    const int Maximo = 50 * 1024 * 1024;
    static readonly Encoding Latin = Encoding.GetEncoding(28591);
    static readonly object TravaLog = new object(), TravaConfig = new object();
    static readonly AutoResetEvent Acordar = new AutoResetEvent(false), AcordarCopia = new AutoResetEvent(false), AcordarEnvio = new AutoResetEvent(false);
    static readonly Queue<byte[]> SoNaMemoria = new Queue<byte[]>();
    static readonly Dictionary<string, string> Config = new Dictionary<string, string>();
    static string arquivoConfig, pasta, fila, erroImpressora = "", erroCopia = "", erroRede = "";
    static readonly object TravaChave = new object(), TravaRecebidos = new object();
    static int contador, ligacoes;
    static string codigoDaChave;
    static byte[] chave;
    static NotifyIcon icone;
    static SynchronizationContext tela;

    [STAThread]
    static int Main(string[] args)
    {
        string aqui = Path.GetDirectoryName(Application.ExecutablePath);
        arquivoConfig = args.Length > 0 && !args[0].StartsWith("--") ? args[0] : Path.Combine(aqui, "local.txt");
        bool semIcone = args.Contains("--sem-icone");
        try
        {
            // local.txt (ao lado do programa) só diz onde fica a pasta dos fechamentos, que tem o config.txt
            if (args.Length == 0) arquivoConfig = Path.Combine(File.ReadAllText(arquivoConfig, Encoding.UTF8).Trim(), "config.txt");
            LerConfig();
            pasta = Path.GetDirectoryName(Path.GetFullPath(arquivoConfig));
            fila = Path.Combine(pasta, "fila");
            Directory.CreateDirectory(fila);
        }
        catch (Exception e) { return Falha("Não consegui ler a configuração. Rode o instalador de novo.\n\n" + e.Message, semIcone); }

        if (args.Contains("--testar-ligacao")) return TestarLigacao();   // usado pelo instalador

        bool primeiro;
        int porta = int.Parse(Valor("porta", "9177"));
        using (new Mutex(true, "OMoinhoFechamentos" + porta, out primeiro))
        {
            if (!primeiro) return 0;                     // já está aberto
            TcpListener ouvinte = new TcpListener(IPAddress.Loopback, porta);
            ouvinte.ExclusiveAddressUse = true;
            try { ouvinte.Start(); }
            catch (SocketException e) { return Falha("A porta " + porta + " está ocupada por outro programa.\n\n" + e.Message, semIcone); }
            Log("Aberto. Impressora: " + Valor("impressora", ""));
            Rodar(delegate { Ouvir(ouvinte); });
            Rodar(Imprimir);
            Rodar(delegate { Levar("destino", "enviados.txt", AcordarCopia, CopiarPara, e => erroCopia = e); });
            Rodar(delegate { Levar("servidor", "entregues.txt", AcordarEnvio, Entregar, e => erroRede = e); });
            if (Principal) Rodar(OuvirRede);
            if (semIcone) { Thread.Sleep(Timeout.Infinite); return 0; }
            Application.EnableVisualStyles();
            tela = new WindowsFormsSynchronizationContext();
            CriarIcone(porta);
            Application.Run();
            icone.Visible = false;
        }
        return 0;
    }

    static int Falha(string texto, bool semIcone)
    {
        Log(texto);
        if (!semIcone) MessageBox.Show(texto, Nome, MessageBoxButtons.OK, MessageBoxIcon.Error);
        return 1;
    }

    static void Rodar(ThreadStart acao)
    {
        Thread t = new Thread(acao);
        t.IsBackground = true;
        t.Start();
    }

    // ------------------------------------------------------------ configuração e registro
    static void LerConfig()
    {
        lock (TravaConfig)
        {
            Config.Clear();
            foreach (string linha in File.ReadAllLines(arquivoConfig, Encoding.UTF8))
            {
                int i = linha.IndexOf('=');
                if (i > 0 && !linha.StartsWith("#")) Config[linha.Substring(0, i).Trim().ToLowerInvariant()] = linha.Substring(i + 1).Trim();
            }
        }
    }

    static string Valor(string chave, string padrao)
    {
        lock (TravaConfig) { string v; return Config.TryGetValue(chave, out v) && v != "" ? v : padrao; }
    }

    static bool Principal { get { return Valor("papel", "") == "principal"; } }

    static void GravarConfig(string chave, string valor)
    {
        lock (TravaConfig)
        {
            Config[chave] = valor;
            File.WriteAllLines(arquivoConfig, Config.Select(p => p.Key + "=" + p.Value).ToArray(), new UTF8Encoding(false));
        }
    }

    static void Log(string texto)
    {
        lock (TravaLog)
        {
            try
            {
                string arquivo = Path.Combine(pasta ?? Path.GetTempPath(), "ajudante.log");
                if (File.Exists(arquivo) && new FileInfo(arquivo).Length > 1000000)
                {
                    File.Delete(arquivo + ".antigo");
                    File.Move(arquivo, arquivo + ".antigo");
                }
                File.AppendAllText(arquivo, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss ") + texto.Replace("\n", " ") + "\r\n", Encoding.UTF8);
            }
            catch (Exception) { }                        // sem registro, o trabalho continua
        }
    }

    // ------------------------------------------------------------ receber o trabalho
    static void Ouvir(TcpListener ouvinte)
    {
        while (true)
        {
            try
            {
                using (TcpClient cliente = ouvinte.AcceptTcpClient())
                {
                    byte[] dados = Receber(cliente);
                    if (dados.Length > 0) Guardar(dados);  // ligação vazia é só o Windows vendo se há alguém
                }
            }
            catch (Exception e) { Log("Erro ao receber: " + e.Message); Thread.Sleep(500); }
        }
    }

    static byte[] Receber(TcpClient cliente)
    {
        cliente.ReceiveTimeout = 120000;
        MemoryStream tudo = new MemoryStream();
        byte[] parte = new byte[65536];
        try
        {
            NetworkStream s = cliente.GetStream();
            int n;
            while ((n = s.Read(parte, 0, parte.Length)) > 0)
            {
                tudo.Write(parte, 0, n);
                if (tudo.Length > Maximo) { Log("Trabalho grande demais: cortado."); break; }
            }
        }
        catch (IOException e) { Log("A ligação caiu no meio do trabalho (" + e.Message + "); vale o que chegou."); }
        return tudo.ToArray();
    }

    static string NovoNome()
    {
        return DateTime.Now.ToString("yyyyMMdd-HHmmss") + "-" + (Interlocked.Increment(ref contador) % 1000).ToString("000");
    }

    static void Escrever(string arquivo, byte[] dados)   // o nome certo só aparece com o arquivo inteiro
    {
        using (FileStream f = new FileStream(arquivo + ".tmp", FileMode.Create)) { f.Write(dados, 0, dados.Length); f.Flush(true); }
        File.Move(arquivo + ".tmp", arquivo);
    }

    static void ParaImprimir(string nome, byte[] dados)
    {
        try { Escrever(Path.Combine(fila, nome + ".imp"), dados); }
        catch (Exception e)
        {
            Log("Sem lugar para a fila (" + e.Message + "): imprimindo da memória.");
            lock (SoNaMemoria) SoNaMemoria.Enqueue(dados);
        }
        Acordar.Set();
    }

    static void Guardar(byte[] dados)
    {
        string nome = NovoNome(), texto = Latin.GetString(dados);
        bool reconhecido = texto.IndexOf("Demonstrativo de Fechamento", StringComparison.OrdinalIgnoreCase) >= 0;
        ParaImprimir(nome, dados);
        if (texto.StartsWith(Teste)) { Log("Teste de impressão"); return; }     // O Moinho não precisa ver o teste
        Match m = Regex.Match(texto, @"Caixa Nro\.*:\s*(\d{1,9})");
        string prefixo = !reconhecido ? "impressao-" : "fechamento-" + (m.Success ? m.Groups[1].Value + "-" : "");
        try
        {
            Escrever(Path.Combine(pasta, prefixo + nome + ".prn"), dados);
            Log("Recebido " + prefixo + nome + " (" + dados.Length + " bytes)");
            if (reconhecido) Avisar("Fechamento " + (m.Success ? m.Groups[1].Value + " " : "") + "salvo para O Moinho.", ToolTipIcon.Info);
            else Avisar("Impressão salva, mas não reconheci o texto de um fechamento.", ToolTipIcon.Warning);
        }
        catch (Exception e)
        {
            Log("Cópia não salva: " + e.Message);
            Avisar("O papel será impresso, mas não consegui salvar a cópia: " + e.Message, ToolTipIcon.Error);
        }
        AcordarCopia.Set();
        AcordarEnvio.Set();
    }

    // ------------------------------------------------------------ imprimir
    static void Imprimir()
    {
        while (true)
        {
            bool certo = true;
            try
            {
                foreach (string arquivo in Directory.GetFiles(fila, "*.imp").OrderBy(x => x, StringComparer.Ordinal))
                {
                    if (!(certo = Mandar(File.ReadAllBytes(arquivo), Path.GetFileNameWithoutExtension(arquivo)))) break;
                    File.Delete(arquivo);
                }
                while (certo)
                {
                    byte[] dados;
                    lock (SoNaMemoria) { if (SoNaMemoria.Count == 0) break; dados = SoNaMemoria.Peek(); }
                    if (certo = Mandar(dados, "fechamento")) lock (SoNaMemoria) SoNaMemoria.Dequeue();
                }
            }
            catch (Exception e) { Log("Erro na fila de impressão: " + e.Message); certo = false; }
            Acordar.WaitOne(certo ? 60000 : 10000);      // com problema, tenta de novo a cada 10 segundos
        }
    }

    static bool Mandar(byte[] dados, string nome)
    {
        string impressora = Valor("impressora", "");
        try
        {
            if (impressora == "") throw new InvalidOperationException("nenhuma impressora escolhida");
            if (string.Equals(impressora, Virtual, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("a impressora escolhida é a do próprio ajudante");
            if (Valor("modo", "igual") == "texto") dados = TextoParaTermica(dados);
            if (impressora.StartsWith("arquivo:")) using (FileStream f = new FileStream(impressora.Substring(8), FileMode.Append)) f.Write(dados, 0, dados.Length);
            else Spool.Mandar(impressora, "Fechamento " + nome, dados);
            if (erroImpressora != "") Avisar("A impressora voltou.", ToolTipIcon.Info);
            erroImpressora = "";
            Log("Impresso " + nome);
            return true;
        }
        catch (Exception e)
        {
            if (erroImpressora != e.Message)
            {
                Log("Não imprimiu " + nome + " em '" + impressora + "': " + e.Message);
                Avisar("Não consegui imprimir em \"" + impressora + "\". O fechamento está guardado e tento de novo sozinho.", ToolTipIcon.Error);
            }
            erroImpressora = e.Message;
            return false;
        }
    }

    // Modo texto: a impressora virtual entrega só letras (folha A4); aqui vira papel de bobina, com corte no fim.
    static byte[] TextoParaTermica(byte[] dados)
    {
        string texto = Encoding.GetEncoding(1252).GetString(dados).Replace("\f", "\n").Replace("\r\n", "\n").Replace('\r', '\n');
        List<string> linhas = Regex.Replace(texto, "[\x00-\x09\x0b-\x1f]", "").Split('\n').Select(x => x.TrimEnd()).ToList();
        int margem = linhas.Where(x => x != "").Select(x => x.Length - x.TrimStart().Length).DefaultIfEmpty(0).Min();
        StringBuilder saida = new StringBuilder();
        int vazias = 9;                                  // tira o branco do começo e o das quebras de página
        foreach (string linha in linhas)
        {
            vazias = linha == "" ? vazias + 1 : 0;
            if (vazias < 2) saida.Append(linha == "" ? "" : linha.Substring(margem)).Append('\n');
        }
        List<byte> r = new List<byte> { 0x1B, 0x40, 0x1B, 0x74, 2 };        // reinicia; tabela de acentos 850
        r.AddRange(Encoding.GetEncoding(850).GetBytes(saida.ToString().TrimEnd() + "\n"));
        r.AddRange(new byte[] { 0x1B, 0x64, 5, 0x1D, 0x56, 66, 0 });        // avança 5 linhas e corta
        return r.ToArray();
    }

    // ------------------------------------------------------------ levar as cópias (outra pasta ou o PC 1)
    // A lista guarda o que já foi; o que falhar fica para a próxima volta, sem limite de tentativas.
    static void Levar(string chave, string nomeLista, AutoResetEvent acordar, Action<string, byte[]> levar, Action<string> situacao)
    {
        string antes = "";
        while (true)
        {
            string destino = Valor(chave, "");
            bool certo = true;
            if (destino != "")
            {
                try
                {
                    string lista = Path.Combine(pasta, nomeLista);
                    HashSet<string> foram = new HashSet<string>(File.Exists(lista) ? File.ReadAllLines(lista) : new string[0], StringComparer.OrdinalIgnoreCase);
                    foreach (string arquivo in Directory.GetFiles(pasta, "*.prn").OrderBy(x => x, StringComparer.Ordinal))
                    {
                        string nome = Path.GetFileName(arquivo);
                        if (foram.Contains(nome)) continue;
                        levar(nome, File.ReadAllBytes(arquivo));
                        File.AppendAllText(lista, nome + "\r\n");
                    }
                    if (antes != "") Log("Voltou a enviar para '" + destino + "'");
                    antes = "";
                }
                catch (Exception e)
                {
                    if (antes != e.Message) Log("Cópia para '" + destino + "' não foi: " + e.Message);
                    antes = e.Message;
                    certo = false;
                }
                situacao(antes);
            }
            acordar.WaitOne(certo ? 300000 : 30000);
        }
    }

    static void CopiarPara(string nome, byte[] dados)
    {
        string alvo = Path.Combine(Valor("destino", ""), nome);
        if (!File.Exists(alvo)) Escrever(alvo, dados);
    }

    // ------------------------------------------------------------ ligação entre os dois computadores
    // PC 1: "OMOINHO1 <número sorteado>"          PC 2: "tipo|PC 2|arquivo|tamanho|sha256|prova"
    // PC 1: "VAI" (só com a prova certa)          PC 2: o arquivo
    // PC 1: "OK <prova>", depois de gravar no disco. O código nunca passa pela rede: a prova é um HMAC feito com ele.
    const string NomeCerto = @"^(fechamento|impressao)-[0-9-]{1,60}\.prn\z";
    static int PortaRede { get { return int.Parse(Valor("porta_rede", "9178")); } }

    static string Hex(byte[] b) { return BitConverter.ToString(b).Replace("-", "").ToLowerInvariant(); }

    static string Prova(string texto)
    {
        string codigo = Regex.Replace(Valor("codigo", "").ToUpperInvariant(), "[^A-Z0-9]", "");
        if (codigo.Length < 8) throw new InvalidOperationException("falta o código de ligação; rode o instalador de novo");
        lock (TravaChave)
        {
            if (codigoDaChave != codigo)
            {
                using (Rfc2898DeriveBytes d = new Rfc2898DeriveBytes(codigo, Encoding.ASCII.GetBytes("O Moinho - fechamentos"), 50000)) chave = d.GetBytes(32);
                codigoDaChave = codigo;
            }
            using (HMACSHA256 h = new HMACSHA256(chave)) return Hex(h.ComputeHash(Encoding.UTF8.GetBytes(texto)));
        }
    }

    static bool Iguais(string a, string b)               // compara sem dar pista de onde está a diferença
    {
        int d = a.Length ^ b.Length;
        for (int i = 0; i < a.Length && i < b.Length; i++) d |= a[i] ^ b[i];
        return d == 0;
    }

    static string LerLinha(Stream s)
    {
        StringBuilder r = new StringBuilder();
        for (int b = s.ReadByte(); b != '\n'; b = s.ReadByte())
        {
            if (b < 0) throw new IOException("a ligação foi fechada no meio");
            if (r.Length >= 1000) throw new IOException("resposta estranha");
            r.Append((char)b);
        }
        return r.ToString();
    }

    static void EscreverLinha(Stream s, string texto)
    {
        byte[] b = Encoding.ASCII.GetBytes(texto + "\n");
        s.Write(b, 0, b.Length);
    }

    static void OuvirRede()
    {
        TcpListener ouvinte = null;
        while (ouvinte == null)
        {
            try
            {
                TcpListener novo = new TcpListener(IPAddress.Parse(Valor("escuta", "0.0.0.0")), PortaRede);
                novo.ExclusiveAddressUse = true;
                novo.Start();
                ouvinte = novo;
                erroRede = "";
                Log("Recebendo do outro caixa na porta " + PortaRede);
            }
            catch (Exception e)
            {
                if (erroRede != e.Message) Log("Não consigo receber do outro caixa: " + e.Message);
                erroRede = e.Message;
                Thread.Sleep(30000);
            }
        }
        while (true)
        {
            try
            {
                TcpClient cliente = ouvinte.AcceptTcpClient();
                if (Interlocked.Increment(ref ligacoes) > 8) { Interlocked.Decrement(ref ligacoes); cliente.Close(); continue; }
                Rodar(delegate
                {
                    try { using (cliente) Atender(cliente); }
                    catch (Exception e) { Log("Ligação do outro caixa interrompida: " + e.Message); }
                    finally { Interlocked.Decrement(ref ligacoes); }
                });
            }
            catch (Exception e) { Log("Erro na rede: " + e.Message); Thread.Sleep(500); }
        }
    }

    static void Atender(TcpClient cliente)
    {
        cliente.ReceiveTimeout = cliente.SendTimeout = 15000;
        NetworkStream s = cliente.GetStream();
        byte[] sorteio = new byte[16];
        using (RNGCryptoServiceProvider r = new RNGCryptoServiceProvider()) r.GetBytes(sorteio);
        string numero = Hex(sorteio);
        EscreverLinha(s, "OMOINHO1 " + numero);
        string linha = LerLinha(s);
        int corte = linha.LastIndexOf('|');
        string pedido = corte < 0 ? "" : linha.Substring(0, corte);
        if (!Iguais(Prova(numero + "|" + pedido), linha.Substring(corte + 1)))
        {
            Thread.Sleep(1000);
            Log("Ligação recusada (código errado): " + cliente.Client.RemoteEndPoint);
            EscreverLinha(s, "ERRO codigo");
            return;
        }
        string[] p = pedido.Split('|');
        int tamanho;
        if (p.Length != 5 || !Regex.IsMatch(p[1], "^PC [2-9]$") || !int.TryParse(p[3], out tamanho) || tamanho < 0 || tamanho > Maximo + 1000000
            || (p[0] == "arquivo" && !Regex.IsMatch(p[2], NomeCerto)))
        {
            EscreverLinha(s, "ERRO pedido");
            return;
        }
        EscreverLinha(s, "VAI");
        if (p[0] == "arquivo")
        {
            byte[] dados = new byte[tamanho];
            for (int lidos = 0, n; lidos < tamanho; lidos += n)
                if ((n = s.Read(dados, lidos, tamanho - lidos)) <= 0) throw new IOException("o arquivo " + p[2] + " não chegou inteiro");
            if (!Iguais(Resumo(dados), p[4])) throw new IOException("o arquivo " + p[2] + " chegou com erro");
            GuardarDoOutro(p[1], p[2], dados);
        }
        EscreverLinha(s, "OK " + Prova("ok|" + numero + "|" + pedido));
    }

    static string Resumo(byte[] dados)
    {
        using (SHA256 h = SHA256.Create()) return Hex(h.ComputeHash(dados));
    }

    static void GuardarDoOutro(string pc, string nome, byte[] dados)     // fica em <pasta>\PC 2; não imprime
    {
        lock (TravaRecebidos)
        {
            string dentro = Path.Combine(pasta, pc), alvo = Path.Combine(dentro, nome);
            Directory.CreateDirectory(dentro);
            for (int i = 2; File.Exists(alvo); i++)
            {
                if (File.ReadAllBytes(alvo).SequenceEqual(dados)) return;     // já tinha chegado: só faltou a confirmação
                alvo = Path.Combine(dentro, Path.GetFileNameWithoutExtension(nome) + "-" + i + ".prn");
            }
            Escrever(alvo, dados);
        }
        Log("Recebido do " + pc + ": " + nome);
        Match m = Regex.Match(nome, @"^fechamento-(\d+)-\d{8}-");
        Avisar("Recebi do " + pc + " o fechamento" + (m.Success ? " " + m.Groups[1].Value : "") + ".", ToolTipIcon.Info);
    }

    static void Entregar(string nome, byte[] dados)
    {
        if (!Regex.IsMatch(nome, NomeCerto)) return;      // arquivo que alguém pôs na pasta à mão não trava os outros
        Falar("arquivo", nome, dados);
        Log("Entregue ao PC 1: " + nome);
    }

    static void Falar(string tipo, string nome, byte[] dados)
    {
        string servidor = Valor("servidor", "");
        using (TcpClient c = new TcpClient())
        {
            IAsyncResult espera = c.BeginConnect(servidor, PortaRede, null, null);
            if (!espera.AsyncWaitHandle.WaitOne(6000)) throw new IOException("o PC 1 (" + servidor + ") não respondeu");
            try { c.EndConnect(espera); }
            catch (SocketException) { throw new IOException("não encontrei o ajudante do PC 1 em " + servidor); }
            c.ReceiveTimeout = c.SendTimeout = 20000;
            NetworkStream s = c.GetStream();
            string ola = LerLinha(s);
            if (!ola.StartsWith("OMOINHO1 ")) throw new IOException("quem respondeu em " + servidor + " não é o ajudante do O Moinho");
            string numero = ola.Substring(9), pedido = string.Join("|", new[] { tipo, Valor("pc", "PC 2"), nome, dados.Length.ToString(), Resumo(dados) });
            EscreverLinha(s, pedido + "|" + Prova(numero + "|" + pedido));
            string resposta = LerLinha(s);
            if (resposta == "ERRO codigo") throw new UnauthorizedAccessException("o código de ligação está errado");
            if (resposta != "VAI") throw new IOException("o PC 1 não aceitou o arquivo");
            s.Write(dados, 0, dados.Length);
            if (!Iguais(LerLinha(s), "OK " + Prova("ok|" + numero + "|" + pedido))) throw new IOException("o PC 1 não confirmou");
        }
    }

    static int TestarLigacao()
    {
        try { Falar("teste", "", new byte[0]); return 0; }
        catch (UnauthorizedAccessException) { return 3; }
        catch (Exception e) { Log("Teste da ligação: " + e.Message); return 2; }
    }

    static string Enderecos()
    {
        try
        {
            return string.Join(" ou ", Dns.GetHostAddresses(Dns.GetHostName()).Where(x => x.AddressFamily == AddressFamily.InterNetwork)
                .Select(x => x.ToString()).ToArray());
        }
        catch (Exception) { return "?"; }
    }

    // ------------------------------------------------------------ ícone perto do relógio
    static void CriarIcone(int porta)
    {
        ContextMenuStrip menu = new ContextMenuStrip();
        menu.Items.Add("Situação", null, delegate { Situacao(); });
        menu.Items.Add("Imprimir de novo o último fechamento", null, delegate { Reimprimir(); });
        menu.Items.Add("Imprimir um teste", null, delegate { Testar(porta); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Abrir a pasta dos fechamentos", null, delegate { Process.Start("explorer.exe", "\"" + pasta + "\""); });
        if (Valor("servidor", "") != "") menu.Items.Add("Testar a ligação com o PC 1", null, delegate { MostrarTeste(); });
        menu.Items.Add("Levar as cópias também para outra pasta...", null, delegate { EscolherDestino(); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Fechar o ajudante", null, delegate
        {
            if (MessageBox.Show("Com o ajudante fechado, os fechamentos ficam esperando e só saem no papel quando ele abrir de novo. Fechar?",
                Nome, MessageBoxButtons.YesNo, MessageBoxIcon.Warning) == DialogResult.Yes) Application.Exit();
        });
        icone = new NotifyIcon();
        icone.Icon = SystemIcons.Information;
        icone.Text = Nome;
        icone.ContextMenuStrip = menu;
        icone.DoubleClick += delegate { Situacao(); };
        icone.Visible = true;
    }

    static void Avisar(string texto, ToolTipIcon tipo)
    {
        if (tela == null || icone == null) return;
        tela.Post(delegate { icone.ShowBalloonTip(6000, Nome, texto, tipo); }, null);
    }

    static FileInfo Ultimo()
    {
        return new DirectoryInfo(pasta).GetFiles("fechamento-*.prn").OrderByDescending(x => x.LastWriteTime).FirstOrDefault();
    }

    static void Situacao()
    {
        FileInfo ultimo = Ultimo();
        int espera = Directory.GetFiles(fila, "*.imp").Length;
        string destino = Valor("destino", "");
        MessageBox.Show("Impressora: " + Valor("impressora", "nenhuma (só recebe)") + (erroImpressora == "" ? "" : "\nProblema: " + erroImpressora)
            + "\nEsperando para imprimir: " + espera
            + "\n\nÚltimo fechamento: " + (ultimo == null ? "nenhum ainda" : ultimo.LastWriteTime.ToString("dd/MM/yyyy HH:mm"))
            + "\nCópias em: " + pasta + (destino == "" ? "" : "\nTambém em: " + destino + (erroCopia == "" ? "" : "\nProblema: " + erroCopia)) + SituacaoDaRede(),
            Nome, MessageBoxButtons.OK, erroImpressora + erroCopia + erroRede == "" ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
    }

    static void MostrarTeste()
    {
        int r = TestarLigacao();
        if (r == 0) { AcordarEnvio.Set(); MessageBox.Show("Ligação com o PC 1 funcionando.", Nome); return; }
        MessageBox.Show(r == 3 ? "O PC 1 respondeu, mas o código de ligação está errado. Rode o instalador de novo e confira o código."
            : "Não consegui falar com o PC 1 (" + Valor("servidor", "") + "). Veja se ele está ligado e na mesma rede.\n\nOs fechamentos ficam guardados aqui e vão sozinhos quando ele voltar.",
            Nome, MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }

    static string SituacaoDaRede()
    {
        string problema = erroRede == "" ? "" : "\nProblema: " + erroRede;
        if (Valor("servidor", "") != "") return "\n\nEste é o " + Valor("pc", "PC 2") + ". Envia para o PC 1 em: " + Valor("servidor", "") + problema;
        if (!Principal) return "";
        string recebidos = "";
        foreach (DirectoryInfo d in new DirectoryInfo(pasta).GetDirectories("PC ?").OrderBy(x => x.Name))
        {
            FileInfo f = d.GetFiles("*.prn").OrderByDescending(x => x.LastWriteTime).FirstOrDefault();
            if (f != null) recebidos += "\nÚltimo recebido do " + d.Name + ": " + f.LastWriteTime.ToString("dd/MM/yyyy HH:mm");
        }
        return "\n\nEste é o PC 1. IP: " + Enderecos() + "\nCódigo de ligação: " + Valor("codigo", "")
            + (recebidos == "" ? "\nNada recebido dos outros caixas ainda." : recebidos) + problema;
    }

    static void Reimprimir()
    {
        FileInfo ultimo = Ultimo();
        if (ultimo == null) { MessageBox.Show("Ainda não há fechamento guardado.", Nome); return; }
        if (MessageBox.Show("Imprimir de novo o fechamento de " + ultimo.LastWriteTime.ToString("dd/MM/yyyy HH:mm") + "?", Nome,
            MessageBoxButtons.YesNo) == DialogResult.Yes) ParaImprimir(NovoNome(), File.ReadAllBytes(ultimo.FullName));
    }

    static void Testar(int porta)                       // passa por todo o caminho, menos o Gourmet e o Windows
    {
        try
        {
            using (TcpClient c = new TcpClient())
            {
                c.Connect(IPAddress.Loopback, porta);
                byte[] b = Encoding.ASCII.GetBytes(Teste + "\n" + DateTime.Now.ToString("dd/MM/yyyy HH:mm:ss") + "\n\n\n\n\n\n");
                c.GetStream().Write(b, 0, b.Length);
                if (Valor("modo", "igual") != "texto") c.GetStream().Write(new byte[] { 0x1D, 0x56, 66, 0 }, 0, 4);
            }
        }
        catch (Exception e) { MessageBox.Show("O teste falhou: " + e.Message, Nome); }
    }

    static void EscolherDestino()
    {
        using (FolderBrowserDialog d = new FolderBrowserDialog())
        {
            d.Description = "Pasta que O Moinho lê (do OneDrive ou compartilhada na rede)";
            d.SelectedPath = Valor("destino", "");
            if (d.ShowDialog() != DialogResult.OK) return;
            if (string.Equals(Path.GetFullPath(d.SelectedPath).TrimEnd('\\'), pasta.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase))
            {
                MessageBox.Show("Esta já é a pasta das cópias. Escolha outra.", Nome);
                return;
            }
            try
            {
                GravarConfig("destino", d.SelectedPath);
                File.Delete(Path.Combine(pasta, "enviados.txt"));       // pasta nova: leva também as cópias antigas
                AcordarCopia.Set();
            }
            catch (Exception e) { MessageBox.Show("Não consegui guardar a escolha: " + e.Message, Nome); }
        }
    }
}

// Entrega bytes prontos a uma impressora do Windows, sem passar pelo desenho do driver.
static class Spool
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    class Documento { public string Nome; public string Saida; public string Tipo; }

    [DllImport("winspool.drv", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool OpenPrinter(string nome, out IntPtr h, IntPtr padrao);
    [DllImport("winspool.drv", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern int StartDocPrinter(IntPtr h, int nivel, [In] Documento d);
    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool StartPagePrinter(IntPtr h);
    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool WritePrinter(IntPtr h, byte[] dados, int n, out int escritos);
    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool EndPagePrinter(IntPtr h);
    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool EndDocPrinter(IntPtr h);
    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool AbortPrinter(IntPtr h);
    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool ClosePrinter(IntPtr h);

    static void Conferir(bool certo) { if (!certo) throw new Win32Exception(Marshal.GetLastWin32Error()); }

    public static void Mandar(string impressora, string titulo, byte[] dados)
    {
        IntPtr h;
        Conferir(OpenPrinter(impressora, out h, IntPtr.Zero));
        try
        {
            Conferir(StartDocPrinter(h, 1, new Documento { Nome = titulo, Tipo = "RAW" }) > 0);
            try
            {
                Conferir(StartPagePrinter(h));
                int escritos;
                Conferir(WritePrinter(h, dados, dados.Length, out escritos));
                if (escritos != dados.Length) throw new IOException("o Windows não aceitou o trabalho inteiro");
                Conferir(EndPagePrinter(h));
            }
            catch (Exception) { AbortPrinter(h); throw; }   // não deixa meio fechamento na fila da impressora
            Conferir(EndDocPrinter(h));
        }
        finally { ClosePrinter(h); }
    }
}
