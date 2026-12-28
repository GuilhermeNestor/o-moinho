// Ajudante de impressão do O Moinho: fica no computador do Gourmet, entre o Gourmet e a impressora térmica.
//
// O instalador cria a impressora "Fechamento O Moinho", que entrega o trabalho nesta porta (só deste computador).
// Para cada trabalho: 1) guarda na fila de impressão; 2) salva a cópia (.prn) para O Moinho ler;
// 3) manda para a impressora de verdade. Se um passo falhar, os outros continuam. O papel vem sempre primeiro:
// sem disco para guardar, imprime direto da memória. Com o ajudante fechado, o Windows segura o trabalho na fila.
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
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

static class Ajudante
{
    const string Nome = "O Moinho - fechamentos";
    const string Virtual = "Fechamento O Moinho";
    const int Maximo = 50 * 1024 * 1024;
    static readonly Encoding Latin = Encoding.GetEncoding(28591);
    static readonly object TravaLog = new object(), TravaConfig = new object();
    static readonly AutoResetEvent Acordar = new AutoResetEvent(false), AcordarCopia = new AutoResetEvent(false);
    static readonly Queue<byte[]> SoNaMemoria = new Queue<byte[]>();
    static readonly Dictionary<string, string> Config = new Dictionary<string, string>();
    static string arquivoConfig, pasta, fila, erroImpressora = "", erroCopia = "";
    static int contador;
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
            Rodar(Copiar);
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

    // ------------------------------------------------------------ levar a cópia para outra pasta (rede ou OneDrive)
    static void Copiar()
    {
        while (true)
        {
            string destino = Valor("destino", "");
            bool certo = true;
            if (destino != "")
            {
                try
                {
                    string lista = Path.Combine(pasta, "enviados.txt");
                    HashSet<string> enviados = new HashSet<string>(File.Exists(lista) ? File.ReadAllLines(lista) : new string[0], StringComparer.OrdinalIgnoreCase);
                    foreach (string arquivo in Directory.GetFiles(pasta, "*.prn").OrderBy(x => x, StringComparer.Ordinal))
                    {
                        string nome = Path.GetFileName(arquivo), alvo = Path.Combine(destino, nome);
                        if (enviados.Contains(nome)) continue;
                        if (!File.Exists(alvo)) Escrever(alvo, File.ReadAllBytes(arquivo));
                        File.AppendAllText(lista, nome + "\r\n");
                    }
                    erroCopia = "";
                }
                catch (Exception e)
                {
                    if (erroCopia != e.Message) Log("Cópia para '" + destino + "' não foi: " + e.Message);
                    erroCopia = e.Message;
                    certo = false;
                }
            }
            AcordarCopia.WaitOne(certo ? 300000 : 60000);
        }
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
        MessageBox.Show("Impressora: " + Valor("impressora", "nenhuma") + (erroImpressora == "" ? "" : "\nProblema: " + erroImpressora)
            + "\nEsperando para imprimir: " + espera
            + "\n\nÚltimo fechamento: " + (ultimo == null ? "nenhum ainda" : ultimo.LastWriteTime.ToString("dd/MM/yyyy HH:mm"))
            + "\nCópias em: " + pasta + (destino == "" ? "" : "\nTambém em: " + destino + (erroCopia == "" ? "" : "\nProblema: " + erroCopia)),
            Nome, MessageBoxButtons.OK, erroImpressora == "" && erroCopia == "" ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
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
                byte[] b = Encoding.ASCII.GetBytes("O MOINHO - TESTE DO AJUDANTE\n" + DateTime.Now.ToString("dd/MM/yyyy HH:mm:ss") + "\n\n\n\n\n\n");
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
