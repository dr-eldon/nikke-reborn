use std::collections::BTreeMap;
use std::env;
use std::path::{Path, PathBuf};
use std::process;
use std::sync::atomic::{self, AtomicBool};

use serde::Serialize;
use serde_json::json;

use nikke_reborn::card;
use nikke_reborn::environment;
use nikke_reborn::{Card, Character, Expansion, Quality, Result};

static DRY: AtomicBool = AtomicBool::new(false);

#[tokio::main(flavor = "local")]
pub async fn main() -> Result<()> {
    let mut args = env::args().peekable();
    let _process = args.next();

    let mut quality = Quality::default();

    while let Some(option) = args.peek().cloned()
        && option.starts_with("--")
    {
        let _ = args.next();

        match option.as_str() {
            "--dry" => {
                DRY.store(true, atomic::Ordering::Relaxed);
            }
            "--ultra" => {
                quality = Quality::Ultra;
            }
            "--low" => {
                quality = Quality::Low;
            }
            _ => {
                eprintln!("unknown option: {option}");
                process::exit(1);
            }
        }
    }

    let expansion_target = args.next();

    let mut server = server()?;

    let mut standards = Vec::new();
    let mut profiles = Vec::new();
    let mut full_arts = Vec::new();
    let mut packs = Vec::new();
    let mut boxes = Vec::new();
    let mut sleeves = Vec::new();
    let mut deckboxes = Vec::new();
    let mut figurines = Vec::new();
    let mut posters = Vec::new();
    let mut poster_icons = Vec::new();
    let mut playmats = Vec::new();

    let expansions = Expansion::list().await?;

    let expansions = expansions
        .iter()
        .filter(|expansion| {
            expansion_target
                .as_ref()
                .is_none_or(|target| expansion.id == *target)
        })
        .collect::<Vec<_>>();

    for expansion in &expansions {
        let output = expansion.output_dir(quality);
        tokio::fs::create_dir_all(&output).await?;

        let cards = expansion.cards().await?;

        standards.extend(
            cards
                .iter()
                .filter_map(|card| standard(expansion, card, quality))
                .filter(|standard| !standard.is_done()),
        );

        profiles.extend(
            cards
                .iter()
                .filter_map(|card| profile(expansion, card, quality))
                .filter(|profile| !profile.is_done()),
        );

        full_arts.extend(
            cards
                .iter()
                .filter_map(|card| full_art(expansion, card, quality))
                .filter(|full_art| !full_art.is_done()),
        );

        packs.push(job(
            output.join("CardPack_Material.png"),
            json!({
                "background": expansion.background.clone(),
                "characters": expansion.featured.to_vec(),
                "logo": expansion.logo.clone(),
            }),
        ));

        boxes.push(job(
            output.join("CardBox_Material.png"),
            json!({
                "background": expansion.background.clone(),
                "characters": expansion.featured.to_vec(),
                "logo": expansion.logo.clone(),
            }),
        ));

        sleeves.extend(expansion.sleeves.iter().map(|sleeve| {
            job(
                output
                    .join(format!("{}_Material", sleeve.file_name()))
                    .with_extension("png"),
                json!({
                    "id": sleeve.model.id,
                    "background": sleeve.background,
                    "title": sleeve.model.name(),
                    "skin": sleeve.skin,
                    "variant": sleeve.variant,
                    "animation": sleeve.animation,
                    "focus": sleeve.focus,
                    "zoom": sleeve.zoom,
                    "time": sleeve.time,
                    "offset_x": sleeve.offset_x,
                    "portrait": sleeve.portrait,
                }),
            )
        }));

        deckboxes.extend(expansion.deckboxes.iter().map(|deckbox| {
            job(
                output
                    .join(format!("{}_Material", deckbox.file_name()))
                    .with_extension("png"),
                json!({
                    "id": deckbox.model.id,
                    "skin": deckbox.skin,
                    "variant": deckbox.variant,
                    "animation": deckbox.animation,
                    "focus": deckbox.focus,
                    "zoom": deckbox.zoom,
                    "time": deckbox.time,
                    "offset_x": deckbox.offset_x,
                    "offset_y": deckbox.offset_y,
                    "color": deckbox.color,
                }),
            )
        }));

        playmats.extend(expansion.playmats.iter().map(|playmat| {
            job(
                output
                    .join(format!("{}_Material", playmat.file_name()))
                    .with_extension("png"),
                json!({
                    "art": playmat.art,
                    "offset": playmat.offset,
                    "box": playmat.box_,
                }),
            )
        }));

        for figurine in expansion.figurines.iter() {
            figurines.push((figurine.clone(), output.clone()));
        }

        for poster in expansion.posters.iter() {
            posters.push(job(
                output
                    .join(format!("{}_Art", poster.file_stem()))
                    .with_extension("png"),
                json!({
                    "file": poster.file,
                    "aspect": poster.aspect,
                }),
            ));

            poster_icons.push(job(
                output
                    .join(format!("{}_Icon", poster.file_stem()))
                    .with_extension("png"),
                json!({ "file": poster.file }),
            ));
        }

        read_dir(environment::images_dir().join("shop"), async |file| {
            copy(file, &output).await
        })
        .await?;

        copy(environment::images_dir().join("Foilmask.png"), &output).await?;
        copy(environment::images_dir().join("Cardback.png"), &output).await?;
        copy(
            environment::meshes_dir().join("PlayMatBox_Mesh.obj"),
            &output,
        )
        .await?;

        let bundle = expansion.bundle().await?;

        tokio::fs::write(
            environment::output_dir()
                .join(expansion.file_name())
                .with_extension("json"),
            &serde_json::to_string_pretty(&bundle).expect("bundle must be serializable"),
        )
        .await?;
    }

    packs.retain(|pack| !pack.is_done());
    boxes.retain(|box_| !box_.is_done());
    sleeves.retain(|sleeve| !sleeve.is_done());
    deckboxes.retain(|deckbox| !deckbox.is_done());
    playmats.retain(|playmat| !playmat.is_done());
    posters.retain(|poster| !poster.is_done());
    poster_icons.retain(|icon| !icon.is_done());

    generate("standard", &standards, quality).await?;
    generate("profile", &profiles, quality).await?;
    generate("full_art", &full_arts, quality).await?;
    generate("box", &boxes, quality).await?;
    generate("pack", &packs, quality).await?;
    generate("sleeve", &sleeves, quality).await?;
    generate("deckbox", &deckboxes, quality).await?;
    generate("poster", &posters, quality).await?;
    generate("poster_icon", &poster_icons, Quality::Normal).await?;
    generate("playmat", &playmats, quality).await?;

    for box_ in boxes {
        snapshot(
            &box_.output,
            environment::meshes_dir().join("CardBox_Mesh.obj"),
            true,
            None,
        )
        .await?;
    }

    for pack in packs {
        snapshot(
            &pack.output,
            environment::meshes_dir().join("CardPackStatic_Mesh_low.obj"),
            false,
            None,
        )
        .await?;
    }

    for sleeve in sleeves {
        snapshot(
            &sleeve.output,
            environment::meshes_dir().join("CardSleeve_Mesh_low.obj"),
            false,
            None,
        )
        .await?;
    }

    for deckbox in deckboxes {
        snapshot(
            &deckbox.output,
            environment::meshes_dir().join("DeckBox_Mesh_low_improved.obj"),
            true,
            None,
        )
        .await?;
    }

    for playmat in playmats {
        snapshot(
            &playmat.output,
            environment::meshes_dir().join("PlayMatFlat_Mesh.obj"),
            false,
            None,
        )
        .await?;
    }

    for (figurine, output) in figurines {
        let material = output
            .join(format!("{}_Material", figurine.file_name()))
            .with_extension("png");

        let mesh = output
            .join(format!("{}_Mesh", figurine.file_name()))
            .with_extension("obj");

        copy(figurine.material(), &material).await?;
        copy(figurine.mesh(), &mesh).await?;

        snapshot(material, mesh, false, Some(&figurine.camera())).await?;
    }

    server.kill().await?;

    if DRY.load(atomic::Ordering::Relaxed) {
        return Ok(());
    }

    let mut manifests = vec![BTreeMap::new(); expansions.len()];
    let (sender, mut receiver) = tokio::sync::mpsc::channel(32);

    for (i, expansion) in expansions.iter().enumerate() {
        let output = expansion.output_dir(quality);
        let mut read_dir = tokio::fs::read_dir(&output).await?;

        while let Some(entry) = read_dir.next_entry().await? {
            use sha2::Digest;

            if !entry.metadata().await?.is_file() {
                continue;
            }

            let path = entry
                .path()
                .strip_prefix(&output)
                .unwrap_or(&entry.path())
                .to_path_buf();

            let sender = sender.clone();

            rayon::spawn(move || match std::fs::read(entry.path()) {
                Ok(bytes) => {
                    let hash = sha2::Sha256::digest(bytes)
                        .as_slice()
                        .iter()
                        .map(|byte| format!("{byte:02x}"))
                        .collect::<String>();

                    let _ = sender.blocking_send(Ok((i, path, hash)));
                }
                Err(error) => {
                    let _ = sender.blocking_send(Err(error));
                }
            });
        }
    }

    drop(sender);

    while let Some((i, path, hash)) = receiver.recv().await.transpose()? {
        manifests[i].insert(path, hash);
    }

    for (expansion, manifest) in expansions.iter().zip(&manifests) {
        let manifest = manifest
            .iter()
            .map(|(path, hash)| format!("{hash} {}", path.display()))
            .collect::<Vec<String>>()
            .join("\n");

        let output = expansion.output_dir(quality);

        tokio::fs::write(
            output.with_extension("sha256"),
            format!("{}/\n{}", output.file_name().unwrap().display(), manifest),
        )
        .await?;
    }

    Ok(())
}

fn standard(expansion: &Expansion, card: &Card, quality: Quality) -> Option<Job> {
    if !matches!(
        card.rarity,
        card::Rarity::Standard | card::Rarity::Rare | card::Rarity::Cover | card::Rarity::Aim
    ) {
        return None;
    }

    Some(job(
        expansion
            .output_dir(quality)
            .join(card.file_name())
            .with_extension("png"),
        json!({
            "id": card.model.id.clone(),
            "background": card.rarity.background().unwrap_or("sky-night").to_owned(),
            "manufacturer": card
                .model
                .character
                .as_ref()
                .and_then(Character::manufacturer),
            "title": card.model.title(),
            "subtitle": card.model.subtitle(),
            "variant": card.rarity.variant(),
            "animation": card.animation.clone(),
            "time": card.rarity.time(),
            "focus": card.focus().to_owned(),
            "monochrome": card.is_monochrome(),
            "inverted": card.is_inverted(),
        }),
    ))
}

fn profile(expansion: &Expansion, card: &Card, quality: Quality) -> Option<Job> {
    let card::Rarity::Profile = &card.rarity else {
        return None;
    };

    Some(job(
        expansion
            .output_dir(quality)
            .join(card.file_name())
            .with_extension("png"),
        json!({
            "id": card.model.id.clone(),
            "background": card.rarity.background().unwrap_or("sky-night").to_owned(),
            "manufacturer": card
                .model
                .character
                .as_ref()
                .and_then(Character::manufacturer),
            "title": card.model.title(),
            "subtitle": card.model.subtitle(),
            "reel": card.reel.join(","),
            "skin": card.skin.clone(),
        }),
    ))
}

fn full_art(expansion: &Expansion, card: &Card, quality: Quality) -> Option<Job> {
    if !matches!(
        card.rarity,
        card::Rarity::Special
            | card::Rarity::Exotic
            | card::Rarity::Goddess
            | card::Rarity::Classified,
    ) {
        return None;
    }

    Some(job(
        expansion
            .output_dir(quality)
            .join(card.file_name())
            .with_extension("png"),
        json!({
            "id": card.model.id.clone(),
            "background": card.rarity.background().map(str::to_owned),
            "variant": card.rarity.variant(),
            "skin": card.skin.clone(),
            "animation": card.animation.clone(),
            "time": card.rarity.time(),
            "focus": card.focus().to_owned(),
            "monochrome": card.is_monochrome(),
        }),
    ))
}

fn server() -> Result<tokio::process::Child> {
    Ok(tokio::process::Command::new("nikke-viewer")
        .arg("--server")
        .kill_on_drop(true)
        .spawn()?)
}

async fn generate(design: &str, jobs: &[Job], quality: Quality) -> Result<()> {
    use std::process;
    use tokio::io::AsyncWriteExt;

    if DRY.load(atomic::Ordering::Relaxed) {
        println!("{design}: {} jobs", jobs.len());
        return Ok(());
    }

    let mut pikke = tokio::process::Command::new("pikke")
        .arg(format!(
            "{}/design/{design}.lua",
            env!("CARGO_MANIFEST_DIR")
        ))
        .arg("--stdin")
        .arg("--release")
        .args(["--threads", "8"])
        .arg("--scale")
        .arg(format!("{:.2}", quality.scale()))
        .arg("--scale-video")
        .arg(format!("{:.2}", quality.scale_video()))
        .arg("--framerate")
        .arg(quality.framerate().to_string())
        .stdin(process::Stdio::piped())
        .spawn()?;

    let mut stdin = pikke.stdin.take().expect("stdin must be piped");

    for job in jobs {
        stdin
            .write_all(&serde_json::to_vec(job).expect("job must be serializable"))
            .await?;
        stdin.write_all(b"\n").await?;
        stdin.flush().await?;
    }

    drop(stdin);
    pikke.wait().await?;

    Ok(())
}

async fn snapshot(
    material: impl AsRef<Path>,
    mesh: impl AsRef<Path>,
    copy: bool,
    config: Option<&Path>,
) -> Result<()> {
    let material = material.as_ref();
    let mesh = mesh.as_ref();
    let config = config.as_ref();

    if DRY.load(atomic::Ordering::Relaxed) {
        println!("{}: {} copy={copy}", material.display(), mesh.display());
        return Ok(());
    }

    let output = material
        .with_file_name(
            material
                .file_name()
                .expect("material must have a filename")
                .to_string_lossy()
                .replace("_Material", "_Item"),
        )
        .with_extension("png");

    if tokio::fs::try_exists(&output).await? {
        return Ok(());
    }

    let mut unity_viewer = tokio::process::Command::new("unity-viewer")
        .arg(mesh)
        .arg(material)
        .arg("--config")
        .arg(config.unwrap_or(&mesh.with_extension("json").as_path()))
        .arg("--out")
        .arg(output)
        .args(["--width", "512"])
        .args(["--height", "512"])
        .spawn()?;

    unity_viewer.wait().await?;

    if copy {
        tokio::fs::copy(
            &mesh,
            material.with_file_name(mesh.file_name().expect("mesh must have a filename")),
        )
        .await?;
    }

    Ok(())
}

async fn read_dir(path: impl AsRef<Path>, f: impl AsyncFn(&Path) -> Result<()>) -> Result<()> {
    let mut read_dir = tokio::fs::read_dir(path).await?;

    while let Some(entry) = read_dir.next_entry().await? {
        f(&entry.path()).await?;
    }

    Ok(())
}

async fn copy(source: impl AsRef<Path>, destination: impl AsRef<Path>) -> Result<()> {
    let source = source.as_ref();
    let destination = destination.as_ref();

    let destination = if destination.extension().is_some() {
        destination.to_path_buf()
    } else {
        destination.join(source.file_name().expect("source must have a filename"))
    };

    let root = env!("CARGO_MANIFEST_DIR");

    if DRY.load(atomic::Ordering::Relaxed) {
        println!(
            "{} -> {}",
            source.strip_prefix(root).unwrap_or(source).display(),
            destination
                .strip_prefix(root)
                .unwrap_or(destination.as_path())
                .display()
        );
        return Ok(());
    }

    println!(
        "{}",
        destination
            .strip_prefix(root)
            .unwrap_or(destination.as_path())
            .display()
    );
    let _ = tokio::fs::copy(source, destination).await?;

    Ok(())
}

#[derive(Debug, Serialize)]
struct Job {
    output: PathBuf,
    #[serde(flatten)]
    metadata: serde_json::Value,
}

impl Job {
    fn is_done(&self) -> bool {
        self.output.is_file()
    }
}

fn job(output: PathBuf, metadata: serde_json::Value) -> Job {
    Job { output, metadata }
}
